"""Human-in-the-Loop Approval Queue.

Manages the PENDING → APPROVED / REJECTED / EDIT_REQUESTED workflow for
counter-narrative content before it reaches deployment.

No content reaches deployment channels without passing through this queue.
Every action is immutably logged to approval_audit.

States:
    PENDING          — generated, awaiting analyst review
    APPROVED         — analyst approved for deployment
    REJECTED         — analyst rejected, will not be deployed
    EDIT_REQUESTED   — analyst wants changes before approval

Audit trail: every state change writes to approval_audit with analyst_id,
timestamp, and optional note.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

# Default TTL: a counter-narrative older than this is considered stale because
# the original narrative may have already mutated or died.
DEFAULT_APPROVAL_TTL_HOURS: int = 6

from app.config.settings import get_settings
from app.services.approval_rules import ApprovalPolicyBlockedError, evaluate_approval_rules
from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres

logger = get_logger("approval_queue")

VALID_STATES = ("PENDING", "APPROVED", "REJECTED", "EDIT_REQUESTED")


class ConcurrentEditError(RuntimeError):
    pass


class EditCycleLimitError(RuntimeError):
    pass


# ── Queue queries ──────────────────────────────────────────────────────────────

def get_pending_approvals(limit: int = 50, risk_filter: Optional[str] = None) -> List[Dict]:
    """Return content formats awaiting approval, ordered by risk then quality.

    Args:
        limit:        Max records to return.
        risk_filter:  If set, filter by narrative risk_level (e.g. 'CRITICAL').

    Returns:
        List of dicts with format + narrative metadata.
    """
    conn = connect()
    try:
        placeholder = _ph()
        cf_clause, cf_params = tenant_clause("cf", placeholder=placeholder)
        gn_clause, gn_params = tenant_clause("gn", placeholder=placeholder)
        now_iso = datetime.now(timezone.utc).isoformat()
        base_sql = f"""
            SELECT
                cf.id            AS format_id,
                cf.narrative_id,
                cf.response_id,
                cf.format_type,
                cf.content,
                cf.char_count,
                cf.quality_score,
                cf.approval_status,
                cf.version,
                cf.edit_cycle_count,
                cf.created_at,
                cf.expires_at,
                CASE
                    WHEN cf.expires_at IS NOT NULL AND cf.expires_at < '{now_iso}'
                    THEN 1 ELSE 0
                END              AS is_stale,
                gn.risk_level,
                gn.label         AS narrative_label,
                (
                    SELECT aa.analyst_id
                    FROM approval_audit aa
                    WHERE aa.content_format_id = cf.id AND aa.tenant_id = cf.tenant_id
                    ORDER BY aa.created_at DESC
                    LIMIT 1
                )                AS latest_reviewer,
                (
                    SELECT aa.action
                    FROM approval_audit aa
                    WHERE aa.content_format_id = cf.id AND aa.tenant_id = cf.tenant_id
                    ORDER BY aa.created_at DESC
                    LIMIT 1
                )                AS latest_review_action,
                (
                    SELECT aa.created_at
                    FROM approval_audit aa
                    WHERE aa.content_format_id = cf.id AND aa.tenant_id = cf.tenant_id
                    ORDER BY aa.created_at DESC
                    LIMIT 1
                )                AS latest_reviewed_at,
                cf.factual_review_status,
                cf.factual_review_notes,
                cf.strategy_id,
                cf.generation_trace_json
            FROM content_formats cf
            JOIN generated_narratives gn ON gn.id = cf.narrative_id
            WHERE cf.approval_status = 'PENDING'
        """
        params: list = [*cf_params, *gn_params]
        base_sql += f" AND {cf_clause} AND {gn_clause}"
        if risk_filter:
            base_sql += f" AND gn.risk_level = {placeholder}"
            params.append(risk_filter.upper())

        # Order: CRITICAL first, then by quality score
        base_sql += f"""
            ORDER BY
                CASE gn.risk_level
                    WHEN 'CRITICAL' THEN 0
                    WHEN 'HIGH'     THEN 1
                    WHEN 'MEDIUM'   THEN 2
                    ELSE                 3
                END,
                cf.quality_score DESC
            LIMIT {placeholder}
        """
        params.append(limit)

        rows = execute(conn, base_sql, params).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Pending approvals fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def get_approval_stats() -> Dict[str, int]:
    """Return counts by approval status."""
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=_ph())
        rows = execute(
            conn,
            f"SELECT approval_status, COUNT(*) AS cnt FROM content_formats WHERE {t_clause} GROUP BY approval_status",
            t_params,
        ).fetchall()
        return {r[0]: r[1] for r in rows}
    except Exception:
        return {}
    finally:
        return_connection(conn)


# ── State transitions ─────────────────────────────────────────────────────────

def approve_format(
    format_id: int,
    analyst_id: str = "analyst",
    note: str = "",
    expected_version: int | None = None,
) -> bool:
    """Approve a content format for deployment.

    Returns True if the record was found and updated.
    """
    return _transition(format_id, "APPROVED", analyst_id, note, expected_version=expected_version)


def reject_format(
    format_id: int,
    analyst_id: str = "analyst",
    reason: str = "",
    expected_version: int | None = None,
) -> bool:
    """Reject a content format. It will not be deployed."""
    return _transition(format_id, "REJECTED", analyst_id, reason, expected_version=expected_version)


def request_edit(
    format_id: int,
    analyst_id: str = "analyst",
    edit_note: str = "",
    expected_version: int | None = None,
) -> bool:
    """Request changes to a content format before approval."""
    conn = connect()
    try:
        now = datetime.now(timezone.utc).isoformat()
        placeholder = _ph()
        state = _get_format_state(conn, format_id)
        if state is None:
            return False
        current_version = state["version"]
        edit_cycles = state["edit_cycle_count"]
        if edit_cycles >= get_settings().approval_max_edit_cycles:
            raise EditCycleLimitError(
                f"Format {format_id} exceeded max edit cycles ({get_settings().approval_max_edit_cycles})"
            )
        version_to_use = current_version if expected_version is None else expected_version
        cur = execute(
            conn,
            f"""
            UPDATE content_formats
            SET approval_status='EDIT_REQUESTED',
                edit_cycle_count={placeholder},
                version=version+1
            WHERE id={placeholder}
              AND approval_status IN ('PENDING','EDIT_REQUESTED')
              AND tenant_id={placeholder}
              AND version={placeholder}
            """,
            (edit_cycles + 1, format_id, get_tenant_id(), version_to_use),
        )
        if cur.rowcount == 0:
            if _format_exists(conn, format_id):
                raise ConcurrentEditError(f"Format {format_id} was modified by another analyst")
            return False

        # Store edit note on generated_responses too (if linked)
        execute(
            conn,
            f"UPDATE generated_responses SET edit_note={placeholder}, approval_status='EDIT_REQUESTED' "
            f"WHERE id=(SELECT response_id FROM content_formats WHERE id={placeholder} AND tenant_id={placeholder}) "
            f"AND tenant_id={placeholder}",
            (edit_note, format_id, get_tenant_id(), get_tenant_id()),
        )

        _write_audit(conn, format_id, "EDIT_REQUESTED", analyst_id, edit_note, now)
        conn.commit()
        logger.info("Format %d: EDIT_REQUESTED by %s", format_id, analyst_id)
        return True
    except Exception as exc:
        logger.error("request_edit failed for format %d: %s", format_id, exc)
        raise
    finally:
        return_connection(conn)


def submit_edit(
    format_id: int,
    edited_text: str,
    analyst_id: str = "analyst",
    expected_version: int | None = None,
) -> bool:
    """Submit an edited version of a format. Resets status to PENDING."""
    conn = connect()
    try:
        now = datetime.now(timezone.utc).isoformat()
        placeholder = _ph()
        state = _get_format_state(conn, format_id)
        if state is None:
            return False
        version_to_use = state["version"] if expected_version is None else expected_version
        cur = execute(
            conn,
            f"""
            UPDATE content_formats
            SET content={placeholder}, approval_status='PENDING', version=version+1
            WHERE id={placeholder}
              AND approval_status='EDIT_REQUESTED'
              AND tenant_id={placeholder}
              AND version={placeholder}
            """,
            (edited_text, format_id, get_tenant_id(), version_to_use),
        )
        if cur.rowcount == 0:
            if _format_exists(conn, format_id):
                raise ConcurrentEditError(f"Format {format_id} was modified by another analyst")
            return False

        # Store edited text on response record
        execute(
            conn,
            f"UPDATE generated_responses SET edited_text={placeholder}, approval_status='PENDING' "
            f"WHERE id=(SELECT response_id FROM content_formats WHERE id={placeholder} AND tenant_id={placeholder}) "
            f"AND tenant_id={placeholder}",
            (edited_text, format_id, get_tenant_id(), get_tenant_id()),
        )

        _write_audit(conn, format_id, "EDITED", analyst_id, f"Edited {len(edited_text)} chars", now)
        conn.commit()
        logger.info("Format %d: edited and re-submitted by %s", format_id, analyst_id)
        return True
    except Exception as exc:
        logger.error("submit_edit failed for format %d: %s", format_id, exc)
        raise
    finally:
        return_connection(conn)


def get_format_by_id(format_id: int) -> Optional[Dict[str, Any]]:
    """Return a single content_formats record with narrative metadata."""
    conn = connect()
    try:
        placeholder = _ph()
        cf_clause, cf_params = tenant_clause("cf", placeholder=placeholder)
        gn_clause, gn_params = tenant_clause("gn", placeholder=placeholder)
        row = execute(
            conn,
            f"""
            SELECT cf.*, gn.risk_level, gn.label AS narrative_label
            FROM content_formats cf
            JOIN generated_narratives gn ON gn.id = cf.narrative_id
            WHERE cf.id = {placeholder} AND {cf_clause} AND {gn_clause}
            """,
            (format_id, *cf_params, *gn_params),
        ).fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        return_connection(conn)


def get_approval_history(format_id: int) -> List[Dict]:
    """Return the full approval audit trail for a content format."""
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=_ph())
        rows = execute(
            conn,
            f"""
            SELECT action, analyst_id, note, created_at
            FROM approval_audit
            WHERE content_format_id = {_ph()} AND {t_clause}
            ORDER BY created_at ASC
            """,
            (format_id, *t_params),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        return_connection(conn)


def get_approved_formats(narrative_id: int) -> List[Dict]:
    """Return all APPROVED content formats for a narrative (ready to deploy)."""
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=_ph())
        rows = execute(
            conn,
            f"""
            SELECT id, format_type, content, quality_score, created_at
            FROM content_formats
            WHERE narrative_id={_ph()} AND approval_status='APPROVED' AND {t_clause}
            ORDER BY quality_score DESC
            """,
            (narrative_id, *t_params),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        return_connection(conn)


# ── Expiry management ─────────────────────────────────────────────────────────

def set_format_expiry(
    format_id: int,
    ttl_hours: int = DEFAULT_APPROVAL_TTL_HOURS,
) -> bool:
    """Set an expiry timestamp on a PENDING content format.

    Called after format creation so the approval queue has a staleness deadline.
    Safe to call multiple times — only updates if expires_at is NULL.

    Args:
        format_id: content_formats.id
        ttl_hours: Hours until the item is considered stale (default: 6).

    Returns:
        True if the expiry was set, False if the format was not found or already had one.
    """
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).isoformat()
    conn = connect()
    try:
        placeholder = _ph()
        cur = execute(
            conn,
            f"""
            UPDATE content_formats
            SET expires_at = {placeholder}
            WHERE id = {placeholder}
              AND tenant_id = {placeholder}
              AND approval_status = 'PENDING'
              AND expires_at IS NULL
            """,
            (expires_at, format_id, get_tenant_id()),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception as exc:
        logger.error("set_format_expiry failed for format %d: %s", format_id, exc)
        return False
    finally:
        return_connection(conn)


def expire_stale_formats(
    analyst_id: str = "system",
    ttl_hours: int = DEFAULT_APPROVAL_TTL_HOURS,
) -> int:
    """Mark all PENDING formats past their expiry as EXPIRED in the audit log.

    Does NOT change approval_status to avoid confusion with REJECTED — instead
    sets expired_at so the queue can filter them. Returns count of expired items.

    Intended to be called by a periodic worker (e.g. hourly).
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = connect()
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)

        rows = execute(
            conn,
            f"""
            SELECT id FROM content_formats
            WHERE approval_status = 'PENDING'
              AND expires_at IS NOT NULL
              AND expires_at < {placeholder}
              AND expired_at IS NULL
              AND {t_clause}
            """,
            (now_iso, *t_params),
        ).fetchall()

        expired_count = 0
        for row in rows:
            fmt_id = row[0]
            execute(
                conn,
                f"UPDATE content_formats SET expired_at = {placeholder} WHERE id = {placeholder} AND {t_clause}",
                (now_iso, fmt_id, *t_params),
            )
            _write_audit(conn, fmt_id, "EXPIRED", analyst_id, f"Auto-expired after {ttl_hours}h TTL", now_iso)
            expired_count += 1

        conn.commit()
        if expired_count:
            logger.info("Expired %d stale PENDING content formats", expired_count)
        return expired_count
    except Exception as exc:
        logger.error("expire_stale_formats failed: %s", exc)
        return 0
    finally:
        return_connection(conn)


# ── Internal ───────────────────────────────────────────────────────────────────

def _transition(
    format_id: int,
    new_status: str,
    analyst_id: str,
    note: str,
    *,
    expected_version: int | None = None,
) -> bool:
    conn = connect()
    try:
        now = datetime.now(timezone.utc).isoformat()
        placeholder = _ph()
        state = _get_format_state(conn, format_id)
        if state is None:
            return False
        version_to_use = state["version"] if expected_version is None else expected_version
        if expected_version is not None and expected_version != state["version"]:
            raise ConcurrentEditError(f"Format {format_id} was modified by another analyst")

        if new_status == "APPROVED":
            record = get_format_by_id(format_id)
            if record is None:
                return False
            evaluation = evaluate_approval_rules(
                record,
                action="approve",
                analyst_id=analyst_id,
                note=note,
                record_audit=True,
            )
            if not evaluation["allow"]:
                raise ApprovalPolicyBlockedError(evaluation)

        # Reject transitions on formats that have already auto-expired
        if new_status == "APPROVED":
            if state["expired_at"]:
                logger.warning(
                    "Format %d was auto-expired at %s — cannot approve a stale item", format_id, state["expired_at"]
                )
                return False

        cur = execute(
            conn,
            f"UPDATE content_formats SET approval_status={placeholder}, version=version+1 "
            f"WHERE id={placeholder} AND tenant_id={placeholder} AND version={placeholder}",
            (new_status, format_id, get_tenant_id(), version_to_use),
        )
        if cur.rowcount == 0:
            if _format_exists(conn, format_id):
                raise ConcurrentEditError(f"Format {format_id} was modified by another analyst")
            return False

        # Mirror status to generated_responses
        execute(
            conn,
            f"UPDATE generated_responses SET approval_status={placeholder}, approved_by={placeholder}, approved_at={placeholder} "
            f"WHERE id=(SELECT response_id FROM content_formats WHERE id={placeholder} AND tenant_id={placeholder}) "
            f"AND tenant_id={placeholder}",
            (new_status, analyst_id, now, format_id, get_tenant_id(), get_tenant_id()),
        )

        _write_audit(conn, format_id, new_status, analyst_id, note, now)
        conn.commit()
        logger.info("Format %d -> %s by %s", format_id, new_status, analyst_id)
        return True
    except Exception as exc:
        logger.error("Approval transition failed for format %d: %s", format_id, exc)
        raise
    finally:
        return_connection(conn)


def _get_format_state(conn: Any, format_id: int) -> Optional[Dict[str, Any]]:
    row = execute(
        conn,
        f"""
        SELECT version, edit_cycle_count, expired_at
        FROM content_formats
        WHERE id={_ph()} AND tenant_id={_ph()}
        """,
        (format_id, get_tenant_id()),
    ).fetchone()
    return dict(row) if row else None


def _format_exists(conn: Any, format_id: int) -> bool:
    row = execute(
        conn,
        f"SELECT id FROM content_formats WHERE id={_ph()} AND tenant_id={_ph()}",
        (format_id, get_tenant_id()),
    ).fetchone()
    return row is not None


def _write_audit(
    conn: Any,
    format_id: int,
    action: str,
    analyst_id: str,
    note: str,
    now: str,
) -> None:
    try:
        placeholder = _ph()
        execute(
            conn,
            f"""
            INSERT INTO approval_audit
            (response_id, content_format_id, action, analyst_id, note, created_at, tenant_id)
            VALUES (
                (SELECT response_id FROM content_formats WHERE id={placeholder} AND tenant_id={placeholder}),
                {placeholder}, {placeholder}, {placeholder}, {placeholder}, {placeholder}, {placeholder}
            )
            """,
            (format_id, get_tenant_id(), format_id, action, analyst_id, note or "", now, get_tenant_id()),
        )
    except Exception as exc:
        logger.debug("Approval audit write failed: %s", exc)


def _ph() -> str:
    return "%s" if is_postgres() else "?"
