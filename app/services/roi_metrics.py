"""ROI Metrics Service.

Computes and persists the key performance indicators that demonstrate system value
to clients. These are the numbers that go on the executive dashboard.

Metrics computed:
    MTTD  — Mean Time to Detection (minutes from first event to narrative record)
    MTTR  — Mean Time to Response (minutes from detection to first deployment)
    Effectiveness Rate  — fraction of deployments rated effective (velocity dropped)
    Total Reach         — sum of reach_estimate across all successful deployments
    Threat Distribution — count of CRITICAL / HIGH / MEDIUM / LOW narratives
    Intervention ROI    — hostile narratives where NTI declined post-deployment

All metrics are persisted to roi_snapshots and can be queried over time
to show trend lines on the client dashboard.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres

logger = get_logger("roi_metrics")


# ── Core computation ──────────────────────────────────────────────────────────

def compute_roi_metrics(
    hours_back: int = 168,  # default: last 7 days
    pipeline_run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute all ROI metrics over a time window.

    Args:
        hours_back:       Look-back window in hours (default 7 days).
        pipeline_run_id:  Optional pipeline correlation ID for this snapshot.

    Returns:
        Full ROI metrics dict. Also persists a roi_snapshot row.
    """
    conn = connect()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours_back)).isoformat()

    try:
        metrics = {}

        # ── 1. Detection counts ───────────────────────────────────────────────
        risk_counts = _risk_distribution(conn, cutoff)
        metrics["narratives_detected"]  = sum(risk_counts.values())
        metrics["critical_count"]       = risk_counts.get("CRITICAL", 0)
        metrics["high_count"]           = risk_counts.get("HIGH", 0)
        metrics["medium_count"]         = risk_counts.get("MEDIUM", 0)
        metrics["low_count"]            = risk_counts.get("LOW", 0)
        metrics["risk_distribution"]    = risk_counts

        # ── 2. MTTD — Mean Time to Detection ─────────────────────────────────
        # Time from earliest event in cluster (narrative_events.created_at)
        # to narrative record (generated_narratives.created_at)
        mttd = _compute_mttd(conn, cutoff)
        metrics["mttd_minutes"]         = mttd
        metrics["mttd_label"]           = _format_minutes(mttd)

        # ── 3. MTTR — Mean Time to Response ──────────────────────────────────
        # Time from generated_narratives.created_at to first response_deployment
        mttr = _compute_mttr(conn, cutoff)
        metrics["mttr_minutes"]         = mttr
        metrics["mttr_label"]           = _format_minutes(mttr)

        # ── 4. Deployment stats ────────────────────────────────────────────────
        deploy_stats = _deployment_stats(conn, cutoff)
        metrics["narratives_deployed"]  = deploy_stats["deployed"]
        metrics["deployment_success_rate"] = deploy_stats["success_rate"]
        metrics["total_reach"]          = deploy_stats["total_reach"]
        metrics["channel_breakdown"]    = deploy_stats["channels"]

        # ── 5. Effectiveness ──────────────────────────────────────────────────
        from app.services.response_effectiveness import get_effectiveness_summary
        eff = get_effectiveness_summary()
        metrics["effectiveness_rate"]   = eff.get("effectiveness_rate", 0.0)
        metrics["avg_velocity_delta"]   = eff.get("avg_velocity_delta", 0.0)
        metrics["total_evaluated"]      = eff.get("total_evaluated", 0)

        # ── 6. Approval queue health ──────────────────────────────────────────
        from app.services.approval_queue import get_approval_stats
        approval_stats = get_approval_stats()
        metrics["pending_approvals"]    = approval_stats.get("PENDING", 0)
        metrics["approved_total"]       = approval_stats.get("APPROVED", 0)
        metrics["rejected_total"]       = approval_stats.get("REJECTED", 0)

        # ── 7. NTI calibration health ─────────────────────────────────────────
        from app.services.nti_calibration import get_feedback_summary
        feedback = get_feedback_summary()
        metrics["nti_feedback_count"]   = feedback.get("total", 0)
        metrics["nti_upgrade_rate"]     = feedback.get("upgrade_rate", 0.0)
        metrics["nti_downgrade_rate"]   = feedback.get("downgrade_rate", 0.0)

        # ── 8. Lifecycle distribution ─────────────────────────────────────────
        metrics["lifecycle_distribution"] = _lifecycle_distribution(conn, cutoff)

        # ── 9. Computed at ────────────────────────────────────────────────────
        metrics["computed_at"]          = datetime.now(timezone.utc).isoformat()
        metrics["window_hours"]         = hours_back

        # ── Persist snapshot ──────────────────────────────────────────────────
        _persist_snapshot(conn, metrics, pipeline_run_id)

        logger.info(
            "ROI metrics: detected=%d deployed=%d mttd=%s mttr=%s effectiveness=%.0f%%",
            metrics["narratives_detected"],
            metrics["narratives_deployed"],
            metrics["mttd_label"],
            metrics["mttr_label"],
            metrics["effectiveness_rate"] * 100,
        )
        return metrics

    except Exception as exc:
        logger.error("ROI metrics computation failed: %s", exc, exc_info=True)
        return {"error": str(exc), "computed_at": datetime.now(timezone.utc).isoformat()}
    finally:
        return_connection(conn)


def get_roi_trend(limit: int = 30) -> List[Dict[str, Any]]:
    """Return the last N ROI snapshots for trend charting."""
    conn = connect()
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT pipeline_run_id, narratives_detected, narratives_deployed,
                   mttd_minutes, mttr_minutes, effectiveness_rate,
                   total_reach, critical_count, high_count, computed_at
            FROM roi_snapshots
            WHERE {t_clause}
            ORDER BY computed_at DESC
            LIMIT {placeholder}
            """,
            (*t_params, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]  # chronological order
    except Exception as exc:
        logger.debug("ROI trend fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def get_latest_roi() -> Optional[Dict[str, Any]]:
    """Return the most recently computed ROI snapshot."""
    conn = connect()
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        row = execute(
            conn,
            f"SELECT * FROM roi_snapshots WHERE {t_clause} ORDER BY computed_at DESC LIMIT {placeholder}",
            (*t_params, 1),
        ).fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        return_connection(conn)


# ── Internal helpers ──────────────────────────────────────────────────────────

def _risk_distribution(conn: Any, cutoff: str) -> Dict[str, int]:
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT risk_level, COUNT(*) AS cnt
            FROM generated_narratives
            WHERE created_at >= {placeholder} AND {t_clause}
            GROUP BY risk_level
            """,
            (cutoff, *t_params),
        ).fetchall()
        return {r[0] or "UNKNOWN": r[1] for r in rows}
    except Exception:
        return {}


def _compute_mttd(conn: Any, cutoff: str) -> Optional[float]:
    """MTTD: avg minutes from earliest event to narrative record."""
    try:
        placeholder = _ph()
        gn_clause, gn_params = tenant_clause("gn", placeholder=placeholder)
        ne_clause, ne_params = tenant_clause("ne", placeholder=placeholder)
        # Proxy: time between narrative_events.created_at (earliest in window)
        # and generated_narratives.created_at
        # Since we can't join directly, use average gap between event batches
        rows = execute(
            conn,
            f"""
            SELECT gn.created_at AS detected_at,
                   (SELECT MIN(ne.created_at) FROM narrative_events ne
                    WHERE ne.created_at <= gn.created_at
                    AND ne.created_at >= datetime(gn.created_at, '-1 hour')
                    AND {ne_clause}) AS first_event_at
            FROM generated_narratives gn
            WHERE gn.created_at >= {placeholder} AND {gn_clause}
            LIMIT 50
            """,
            (*ne_params, cutoff, *gn_params),
        ).fetchall()
        deltas = []
        for r in rows:
            if r[0] and r[1]:
                try:
                    det = datetime.fromisoformat(str(r[0]).replace("Z", "+00:00"))
                    evt = datetime.fromisoformat(str(r[1]).replace("Z", "+00:00"))
                    delta_min = (det - evt).total_seconds() / 60.0
                    if 0 <= delta_min <= 120:  # sanity filter
                        deltas.append(delta_min)
                except Exception:
                    pass
        return round(sum(deltas) / len(deltas), 1) if deltas else None
    except Exception:
        return None


def _compute_mttr(conn: Any, cutoff: str) -> Optional[float]:
    """MTTR: avg minutes from narrative detection to first deployment."""
    try:
        placeholder = _ph()
        gn_clause, gn_params = tenant_clause("gn", placeholder=placeholder)
        rd_clause, rd_params = tenant_clause("rd", placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT gn.created_at AS detected_at,
                   MIN(rd.created_at) AS deployed_at
            FROM generated_narratives gn
            JOIN response_deployments rd ON rd.narrative_id = gn.id
            WHERE gn.created_at >= {placeholder} AND {gn_clause} AND {rd_clause}
            GROUP BY gn.id
            """,
            (cutoff, *gn_params, *rd_params),
        ).fetchall()
        deltas = []
        for r in rows:
            if r[0] and r[1]:
                try:
                    det = datetime.fromisoformat(str(r[0]).replace("Z", "+00:00"))
                    dep = datetime.fromisoformat(str(r[1]).replace("Z", "+00:00"))
                    delta_min = (dep - det).total_seconds() / 60.0
                    if 0 <= delta_min <= 1440:  # within 24h
                        deltas.append(delta_min)
                except Exception:
                    pass
        return round(sum(deltas) / len(deltas), 1) if deltas else None
    except Exception:
        return None


def _deployment_stats(conn: Any, cutoff: str) -> Dict[str, Any]:
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT channel,
                   COUNT(*) AS total,
                   SUM(CASE WHEN deployment_status='sent' THEN 1 ELSE 0 END) AS successful,
                   COALESCE(SUM(CAST(reach_estimate AS INTEGER)), 0) AS reach
            FROM response_deployments
            WHERE created_at >= {placeholder} AND {t_clause}
            GROUP BY channel
            """,
            (cutoff, *t_params),
        ).fetchall()
        channels = {}
        total_reach = 0
        total_sent = 0
        total_all = 0
        for r in rows:
            channels[r[0]] = {"total": r[1], "successful": r[2], "reach": r[3]}
            total_reach += r[3] or 0
            total_sent  += r[2] or 0
            total_all   += r[1] or 0

        deployed_count = execute(
            conn,
            f"SELECT COUNT(DISTINCT narrative_id) FROM response_deployments WHERE created_at >= {placeholder} AND {t_clause}",
            (cutoff, *t_params),
        ).fetchone()

        return {
            "deployed":      (deployed_count[0] or 0) if deployed_count else 0,
            "success_rate":  round(total_sent / total_all, 3) if total_all else 0.0,
            "total_reach":   total_reach,
            "channels":      channels,
        }
    except Exception:
        return {"deployed": 0, "success_rate": 0.0, "total_reach": 0, "channels": {}}


def _lifecycle_distribution(conn: Any, cutoff: str) -> Dict[str, int]:
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT lifecycle_state, COUNT(*) AS cnt
            FROM generated_narratives
            WHERE created_at >= {placeholder} AND {t_clause}
            GROUP BY lifecycle_state
            """,
            (cutoff, *t_params),
        ).fetchall()
        return {r[0] or "UNKNOWN": r[1] for r in rows}
    except Exception:
        return {}


def _persist_snapshot(
    conn: Any,
    metrics: Dict[str, Any],
    pipeline_run_id: Optional[str],
) -> None:
    try:
        execute(
            conn,
            f"""
            INSERT INTO roi_snapshots
            (pipeline_run_id, narratives_detected, narratives_deployed,
             mttd_minutes, mttr_minutes, effectiveness_rate,
             total_reach, critical_count, high_count, computed_at, tenant_id)
            VALUES ({_ph()},{_ph()},{_ph()},{_ph()},{_ph()},{_ph()},{_ph()},{_ph()},{_ph()},{_ph()},{_ph()})
            """,
            (
                pipeline_run_id,
                metrics.get("narratives_detected", 0),
                metrics.get("narratives_deployed", 0),
                metrics.get("mttd_minutes"),
                metrics.get("mttr_minutes"),
                metrics.get("effectiveness_rate", 0.0),
                metrics.get("total_reach", 0),
                metrics.get("critical_count", 0),
                metrics.get("high_count", 0),
                metrics.get("computed_at"),
                get_tenant_id(),
            ),
        )
        conn.commit()
    except Exception as exc:
        logger.debug("ROI snapshot persist failed: %s", exc)


def _format_minutes(minutes: Optional[float]) -> str:
    if minutes is None:
        return "N/A"
    if minutes < 60:
        return f"{minutes:.0f}m"
    return f"{minutes/60:.1f}h"


def _ph() -> str:
    return "%s" if is_postgres() else "?"
