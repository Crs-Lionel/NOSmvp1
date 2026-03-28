"""Source reliability scoring service.

Tracks per-source accuracy over time. Each time a narrative from a source is
corroborated (confirmed by 2+ independent sources) or contradicted (refuted),
the reliability score is updated via Bayesian-style smoothing.

Reliability score formula:
    score = (corroborated + alpha) / (corroborated + contradicted + alpha + beta)

where alpha=2, beta=1 provide a prior favouring trustworthiness for new sources.

Reliability tiers:
    HIGH    score >= 0.70   trusted sources (major news, academic)
    MEDIUM  score >= 0.45   mixed reliability
    LOW     score <  0.45   frequent contradictions / low corroboration
    UNKNOWN no data yet

Usage:
    from app.services.source_reliability import record_corroboration, get_reliability

    record_corroboration("bbc_rss", corroborated=True)
    info = get_reliability("bbc_rss")
    # {"source": "bbc_rss", "reliability_score": 0.83, "reliability_tier": "HIGH", ...}
"""

from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres
from app.services.logger import get_logger

logger = get_logger("source_reliability")

_ALPHA = 2.0   # prior corroboration pseudo-count
_BETA = 1.0    # prior contradiction pseudo-count

_TIER_HIGH = 0.70
_TIER_LOW = 0.45


def _ph() -> str:
    return "%s" if is_postgres() else "?"


def _compute_tier(score: float) -> str:
    if score >= _TIER_HIGH:
        return "HIGH"
    if score >= _TIER_LOW:
        return "MEDIUM"
    return "LOW"


def _compute_score(corroborated: int, contradicted: int) -> float:
    return (corroborated + _ALPHA) / (corroborated + contradicted + _ALPHA + _BETA)


def record_corroboration(source: str, corroborated: bool) -> None:
    """Increment corroboration or contradiction counter for a source."""
    ph = _ph()
    now = datetime.now(timezone.utc).isoformat()
    conn = connect()
    try:
        # Upsert — ensure row exists
        conflict_target = "(tenant_id, source)"
        execute(
            conn,
            f"""
            INSERT INTO source_reliability (source, total_published, corroborated, contradicted,
                reliability_score, reliability_tier, updated_at, tenant_id)
            VALUES ({ph}, 1, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})
            ON CONFLICT {conflict_target} DO UPDATE SET
                total_published = source_reliability.total_published + 1,
                corroborated    = source_reliability.corroborated + {ph},
                contradicted    = source_reliability.contradicted + {ph},
                updated_at      = {ph}
            """,
            (
                source,
                1 if corroborated else 0,
                0 if corroborated else 1,
                _compute_score(1 if corroborated else 0, 0 if corroborated else 1),
                _compute_tier(_compute_score(1 if corroborated else 0, 0 if corroborated else 1)),
                now,
                get_tenant_id(),
                1 if corroborated else 0,
                0 if corroborated else 1,
                now,
            ),
        )
        # Recompute score from fresh totals
        row = execute(
            conn,
            f"SELECT corroborated, contradicted FROM source_reliability WHERE source = {ph} AND tenant_id = {ph}",
            (source, get_tenant_id()),
        ).fetchone()
        if row:
            row = dict(row)
            new_score = _compute_score(row["corroborated"], row["contradicted"])
            new_tier = _compute_tier(new_score)
            execute(
                conn,
                f"UPDATE source_reliability SET reliability_score = {ph}, reliability_tier = {ph}, updated_at = {ph} WHERE source = {ph} AND tenant_id = {ph}",
                (new_score, new_tier, now, source, get_tenant_id()),
            )
        conn.commit()
    except Exception as exc:
        logger.debug("source_reliability update failed for %r: %s", source, exc)
    finally:
        return_connection(conn)


def record_published(source: str, count: int = 1) -> None:
    """Record that a source published N events (without corroboration outcome yet)."""
    ph = _ph()
    now = datetime.now(timezone.utc).isoformat()
    conn = connect()
    try:
        conflict_target = "(tenant_id, source)"
        execute(
            conn,
            f"""
            INSERT INTO source_reliability (source, total_published, corroborated, contradicted,
                reliability_score, reliability_tier, updated_at, tenant_id)
            VALUES ({ph}, {ph}, 0, 0, {ph}, 'UNKNOWN', {ph}, {ph})
            ON CONFLICT {conflict_target} DO UPDATE SET
                total_published = source_reliability.total_published + {ph},
                updated_at      = {ph}
            """,
            (source, count, _compute_score(0, 0), now, get_tenant_id(), count, now),
        )
        conn.commit()
    except Exception as exc:
        logger.debug("source_reliability record_published failed for %r: %s", source, exc)
    finally:
        return_connection(conn)


def get_reliability(source: str) -> Dict[str, Any]:
    """Return reliability info for a single source."""
    ph = _ph()
    conn = connect()
    try:
        row = execute(
            conn,
            f"SELECT * FROM source_reliability WHERE source = {ph} AND tenant_id = {ph}",
            (source, get_tenant_id()),
        ).fetchone()
        if row:
            return _format(dict(row))
    except Exception as exc:
        logger.debug("source_reliability get failed for %r: %s", source, exc)
    finally:
        return_connection(conn)
    return {
        "source": source,
        "total_published": 0,
        "corroborated": 0,
        "contradicted": 0,
        "reliability_score": round(_compute_score(0, 0), 4),
        "reliability_tier": "UNKNOWN",
        "avg_amplification": None,
        "updated_at": None,
    }


def get_all_reliability(limit: int = 100) -> List[Dict[str, Any]]:
    """Return reliability info for all sources, ordered by score descending."""
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=_ph())
        rows = execute(
            conn,
            f"SELECT * FROM source_reliability WHERE {t_clause} ORDER BY reliability_score DESC LIMIT {limit}",
            t_params,
        ).fetchall()
        return [_format(dict(r)) for r in rows]
    except Exception as exc:
        logger.debug("source_reliability get_all failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def _format(row: dict) -> Dict[str, Any]:
    return {
        "source": row.get("source"),
        "total_published": row.get("total_published", 0),
        "corroborated": row.get("corroborated", 0),
        "contradicted": row.get("contradicted", 0),
        "reliability_score": round(float(row.get("reliability_score", 0.5)), 4),
        "reliability_tier": row.get("reliability_tier", "UNKNOWN"),
        "avg_amplification": row.get("avg_amplification"),
        "updated_at": row.get("updated_at"),
    }
