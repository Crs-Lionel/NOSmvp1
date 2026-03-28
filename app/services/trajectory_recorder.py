"""
Narrative Trajectory Recorder for Narrative OS.

Records NTI snapshots at key lifecycle moments to enable before/after
intervention curves — the backbone of the MEASURE pillar.

Snapshot types:
    pre_deploy  — captured immediately before a counter-narrative is deployed
    t24h        — captured 24 hours after deployment
    t72h        — captured 72 hours after deployment
    current     — on-demand snapshot for real-time comparison

The data feeds:
  - Dashboard "Trajectory" panel (NTI curve over time)
  - A/B test velocity_delta computation (pre vs post NTI change)
  - ROI snapshot effectiveness_rate calculation
  - CTO/investor reports ("NTI dropped 32% in 48h after intervention")

Usage:
    from app.services.trajectory_recorder import record_pre_deploy, schedule_followups

    # Call before deploying a response
    snapshot_id = record_pre_deploy(narrative_id=42, response_id=7)

    # Worker periodically calls this to record T+24h and T+72h snapshots
    from app.services.trajectory_recorder import evaluate_pending_snapshots
    evaluate_pending_snapshots()
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres

logger = get_logger("trajectory_recorder")

_PH = lambda: "%s" if is_postgres() else "?"  # noqa: E731


# ── Core snapshot recording ────────────────────────────────────────────────────

def record_snapshot(
    narrative_id: int,
    snapshot_type: str,
    *,
    response_id: Optional[int] = None,
) -> Optional[int]:
    """Capture current NTI, velocity, and lifecycle state for a narrative.

    Args:
        narrative_id:  generated_narratives.id
        snapshot_type: 'pre_deploy' | 't24h' | 't72h' | 'current'
        response_id:   response_deployments.id to link snapshot to (optional)

    Returns:
        narrative_trajectory.id or None on failure.
    """
    ph = _PH()
    now = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()

    nti_score, nti_tier = _get_nti(narrative_id)
    velocity = _get_velocity(narrative_id)
    post_count = _get_post_count(narrative_id)
    lifecycle_state = _get_lifecycle(narrative_id)

    conn = connect()
    try:
        execute(
            conn,
            f"""
            INSERT INTO narrative_trajectory
            (narrative_id, snapshot_type, nti_score, nti_tier,
             velocity, post_count, lifecycle_state, recorded_at, tenant_id)
            VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})
            """,
            (narrative_id, snapshot_type, nti_score, nti_tier,
             velocity, post_count, lifecycle_state, now, tenant_id),
        )
        conn.commit()
        row = conn.execute("SELECT last_insert_rowid()").fetchone()
        snap_id = row[0] if row else None

        # If pre_deploy, schedule T+24h and T+72h evaluations
        if snapshot_type == "pre_deploy" and response_id is not None:
            _schedule_followups(narrative_id, response_id, snap_id, now, conn)

        logger.info(
            "Trajectory snapshot: narrative=%d type=%s nti=%.1f velocity=%.2f id=%s",
            narrative_id, snapshot_type, nti_score or 0, velocity, snap_id,
        )
        return snap_id
    except Exception as exc:
        logger.warning("Trajectory snapshot failed for narrative %d: %s", narrative_id, exc)
        return None
    finally:
        return_connection(conn)


def record_pre_deploy(narrative_id: int, response_id: int) -> Optional[int]:
    """Convenience wrapper: record a pre-deployment snapshot."""
    return record_snapshot(narrative_id, "pre_deploy", response_id=response_id)


def record_current(narrative_id: int) -> Optional[int]:
    """Convenience wrapper: record an on-demand snapshot."""
    return record_snapshot(narrative_id, "current")


# ── Follow-up evaluation ───────────────────────────────────────────────────────

def _schedule_followups(
    narrative_id: int,
    response_id: int,
    snap_id: Optional[int],
    deploy_at: str,
    conn,
) -> None:
    """Write pending follow-up snapshot requests to trajectory_followups table."""
    ph = _PH()
    try:
        execute(conn, """
            CREATE TABLE IF NOT EXISTS trajectory_followups (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                narrative_id    INTEGER NOT NULL,
                response_id     INTEGER NOT NULL,
                pre_snap_id     INTEGER,
                due_at          TEXT NOT NULL,
                snapshot_type   TEXT NOT NULL,
                completed       INTEGER NOT NULL DEFAULT 0,
                tenant_id       TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
        """, ())

        deploy_dt = datetime.fromisoformat(deploy_at.replace("Z", "+00:00"))
        for offset_hours, snap_type in [(24, "t24h"), (72, "t72h")]:
            due_at = (deploy_dt + timedelta(hours=offset_hours)).isoformat()
            execute(
                conn,
                f"""
                INSERT INTO trajectory_followups
                (narrative_id, response_id, pre_snap_id, due_at, snapshot_type, completed, tenant_id)
                VALUES ({ph},{ph},{ph},{ph},{ph},0,{ph})
                """,
                (narrative_id, response_id, snap_id, due_at, snap_type, get_tenant_id()),
            )
    except Exception as exc:
        logger.debug("Follow-up scheduling failed: %s", exc)


def evaluate_pending_snapshots() -> dict:
    """Record T+24h and T+72h snapshots that are now due.

    Called periodically by the purge_worker or retention_worker.
    Returns a summary dict.
    """
    ph = _PH()
    now = datetime.now(timezone.utc).isoformat()
    summary = {"evaluated": 0, "skipped": 0}
    tenant_id = get_tenant_id()

    conn = connect()
    try:
        # Ensure table exists
        execute(conn, """
            CREATE TABLE IF NOT EXISTS trajectory_followups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                narrative_id INTEGER NOT NULL,
                response_id INTEGER NOT NULL,
                pre_snap_id INTEGER,
                due_at TEXT NOT NULL,
                snapshot_type TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
        """, ())

        rows = execute(
            conn,
            f"SELECT id, narrative_id, response_id, snapshot_type "
            f"FROM trajectory_followups WHERE completed=0 AND due_at <= {ph} AND tenant_id = {ph}",
            (now, tenant_id),
        ).fetchall()

        for row in rows:
            row = dict(row)
            snap_id = record_snapshot(
                row["narrative_id"],
                row["snapshot_type"],
                response_id=row["response_id"],
            )
            if snap_id:
                execute(
                    conn,
                    f"UPDATE trajectory_followups SET completed=1 WHERE id={ph} AND tenant_id = {ph}",
                    (row["id"], tenant_id),
                )
                summary["evaluated"] += 1

                # Also update A/B test velocity_delta if applicable
                _update_ab_velocity_delta(
                    row["narrative_id"],
                    row["response_id"],
                    row["snapshot_type"],
                    conn,
                )

                # Phase 5: update Action node outcome after T+72h measurement
                if row["snapshot_type"] == "t72h":
                    _update_action_outcome(row["narrative_id"], conn)
            else:
                summary["skipped"] += 1

        conn.commit()
    except Exception as exc:
        logger.debug("Pending snapshot evaluation failed: %s", exc)
    finally:
        return_connection(conn)

    if summary["evaluated"]:
        logger.info("Trajectory follow-ups: %s", summary)
    return summary


def _update_action_outcome(narrative_id: int, conn) -> None:
    """Phase 5: after T+72h snapshot, compute verdict and persist to ont_actions.

    Looks up the intervention summary for this narrative, then updates any
    Action nodes in ont_actions that are still OUTCOME=UNKNOWN.
    """
    ph = _PH()
    try:
        summary = get_intervention_summary(narrative_id)
        if not summary:
            return

        verdict = summary.get("verdict", "stable")
        nti_delta = summary.get("nti_delta")
        post_nti = summary.get("post_nti")

        outcome = (
            "EFFECTIVE" if verdict == "reduced"
            else "INEFFECTIVE" if verdict == "increased"
            else "UNKNOWN"
        )

        # Resolve ont_narrative_id from the legacy narrative_id via fingerprint
        # (ont_narratives.id is MD5-based; we look it up via narrative_record)
        try:
            from app.storage.db_provider import connect as _connect, return_connection as _return
            ont_conn = _connect()
            try:
                cur = ont_conn.cursor()
                cur.execute(
                    f"SELECT label FROM generated_narratives WHERE id = {ph} AND tenant_id = {ph}",
                    (narrative_id, get_tenant_id()),
                )
                row = cur.fetchone()
                if row:
                    fingerprint = dict(row).get("label") or ""
                    import hashlib
                    body = fingerprint.split("||")[0].strip() if "||" in fingerprint else fingerprint
                    ont_narr_id = hashlib.md5(body.encode()).hexdigest()

                    from app.ontology.action_writer import update_action_outcome
                    # Update all UNKNOWN actions for this ont narrative
                    cur.execute(
                        f"SELECT id FROM ont_actions WHERE narrative_id = {ph} AND outcome = 'UNKNOWN'",
                        (ont_narr_id,),
                    )
                    action_rows = cur.fetchall() or []
                    for ar in action_rows:
                        action_id = dict(ar).get("id") or ar[0]
                        update_action_outcome(cur, action_id, outcome, post_nti)

                    ont_conn.commit()
            finally:
                _return(ont_conn)
        except Exception as exc:
            logger.debug("Action outcome update from trajectory skipped: %s", exc)

    except Exception as exc:
        logger.debug("_update_action_outcome failed for narrative %d: %s", narrative_id, exc)


def _update_ab_velocity_delta(
    narrative_id: int,
    response_id: int,
    snapshot_type: str,
    conn,
) -> None:
    """After a T+24h snapshot, update any related A/B test result with velocity_delta."""
    if snapshot_type != "t24h":
        return
    ph = _PH()
    try:
        # Get pre_deploy velocity for this narrative
        pre_row = execute(
            conn,
            f"""
            SELECT velocity FROM narrative_trajectory
            WHERE narrative_id={ph} AND snapshot_type='pre_deploy' AND tenant_id={ph}
            ORDER BY recorded_at DESC LIMIT 1
            """,
            (narrative_id, get_tenant_id()),
        ).fetchone()

        post_row = execute(
            conn,
            f"""
            SELECT velocity FROM narrative_trajectory
            WHERE narrative_id={ph} AND snapshot_type='t24h' AND tenant_id={ph}
            ORDER BY recorded_at DESC LIMIT 1
            """,
            (narrative_id, get_tenant_id()),
        ).fetchone()

        if not pre_row or not post_row:
            return

        pre_v = dict(pre_row).get("velocity") or 1.0
        post_v = dict(post_row).get("velocity") or 1.0
        delta = post_v - pre_v

        # Update any A/B test assignments linked to this response
        execute(
            conn,
            f"""
            UPDATE ab_test_results SET velocity_delta={ph}
            WHERE test_id IN (
                SELECT test_id FROM ab_test_assignments WHERE narrative_id={ph} AND tenant_id={ph}
            ) AND velocity_delta IS NULL AND tenant_id={ph}
            """,
            (round(delta, 4), narrative_id, get_tenant_id(), get_tenant_id()),
        )
    except Exception as exc:
        logger.debug("A/B velocity delta update failed: %s", exc)


# ── Data retrieval ─────────────────────────────────────────────────────────────

def get_trajectory(narrative_id: int) -> list[dict]:
    """Return all trajectory snapshots for a narrative, sorted by time."""
    conn = connect()
    ph = _PH()
    try:
        tenant_id = get_tenant_id()
        rows = execute(
            conn,
            f"""
            SELECT snapshot_type, nti_score, nti_tier, velocity,
                   post_count, lifecycle_state, recorded_at
            FROM narrative_trajectory
            WHERE narrative_id = {ph} AND tenant_id = {ph}
            ORDER BY recorded_at ASC
            """,
            (narrative_id, tenant_id),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        return_connection(conn)


def get_intervention_summary(narrative_id: int) -> dict:
    """Return a before/after summary: pre_deploy NTI vs latest t24h/t72h NTI."""
    snapshots = get_trajectory(narrative_id)
    if not snapshots:
        return {}

    pre = next((s for s in reversed(snapshots) if s["snapshot_type"] == "pre_deploy"), None)
    post72 = next((s for s in reversed(snapshots) if s["snapshot_type"] == "t72h"), None)
    post24 = next((s for s in reversed(snapshots) if s["snapshot_type"] == "t24h"), None)
    best_post = post72 or post24

    if not pre:
        return {}

    pre_nti = pre.get("nti_score") or 0
    post_nti = (best_post or {}).get("nti_score") or pre_nti
    delta = post_nti - pre_nti

    return {
        "narrative_id":   narrative_id,
        "pre_nti":        round(pre_nti, 1),
        "post_nti":       round(post_nti, 1),
        "nti_delta":      round(delta, 1),
        "pct_change":     round(delta / pre_nti * 100, 1) if pre_nti else 0.0,
        "pre_velocity":   pre.get("velocity"),
        "post_velocity":  (best_post or {}).get("velocity"),
        "window_hours":   72 if post72 else 24 if post24 else 0,
        "verdict":        "reduced" if delta < -5 else "increased" if delta > 5 else "stable",
    }


# ── NTI / velocity helpers ─────────────────────────────────────────────────────

def _get_nti(narrative_id: int) -> tuple:
    ph = _PH()
    try:
        from app.storage.db_provider import connect as _connect
        conn = _connect()
        row = execute(
            conn,
            f"SELECT nti_score, nti_tier FROM nti_scores WHERE narrative_id={ph} AND tenant_id={ph} ORDER BY computed_at DESC LIMIT 1",
            (narrative_id, get_tenant_id()),
        ).fetchone()
        return_connection(conn)
        if row:
            r = dict(row)
            return r.get("nti_score"), r.get("nti_tier")
    except Exception:
        pass
    return None, None


def _get_velocity(narrative_id: int) -> float:
    try:
        from app.intelligence.narrative_velocity import detect_velocity
        return detect_velocity(narrative_id=narrative_id)
    except Exception:
        return 1.0


def _get_post_count(narrative_id: int) -> int:
    ph = _PH()
    try:
        conn = connect()
        row = execute(
            conn,
            f"SELECT COUNT(*) AS cnt FROM narrative_event_links WHERE narrative_id={ph}",
            (narrative_id,),
        ).fetchone()
        return_connection(conn)
        return dict(row).get("cnt", 0) if row else 0
    except Exception:
        return 0


def _get_lifecycle(narrative_id: int) -> Optional[str]:
    ph = _PH()
    try:
        conn = connect()
        row = execute(
            conn,
            f"""
            SELECT lifecycle_state
            FROM generated_narratives
            WHERE id={ph} AND tenant_id={ph}
            ORDER BY lifecycle_updated_at DESC
            LIMIT 1
            """,
            (narrative_id, get_tenant_id()),
        ).fetchone()
        return_connection(conn)
        return dict(row).get("lifecycle_state") if row else None
    except Exception:
        return None
