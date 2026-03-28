"""Narrative Trajectory Tracker.

Records time-series NTI + velocity snapshots for each narrative to measure
the impact of counter-narrative deployments.

Snapshot types:
    pre_deploy  — recorded immediately when pipeline runs (T=0 baseline)
    t24h        — 24 hours after pre_deploy snapshot
    t72h        — 72 hours after pre_deploy snapshot
    current     — latest live snapshot (overwrites previous 'current')

The trajectory enables:
  1. Attribution: did the narrative decline after our deployment?
  2. Organic decay separation: was the decline due to intervention or natural decay?
  3. ROI measurement: MTTD, MTTR, effectiveness rate

Attribution model:
    expected_organic_decay = recency_decay_transform(hours_since_active).normalized
    intervention_effect    = (pre_nti - post_nti) - (pre_nti * (1 - expected_organic_decay))
    if intervention_effect > 5.0 → deployment attributed as CAUSAL
    if intervention_effect > 0.0 → deployment attributed as CONTRIBUTING
    else                          → deployment attributed as NEUTRAL / ORGANIC_DECAY
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres

logger = get_logger("trajectory_tracker")

SNAPSHOT_WINDOWS = {
    "t24h": 24.0,
    "t72h": 72.0,
}

CAUSAL_THRESHOLD       = 5.0   # NTI points beyond organic decay = causal attribution
CONTRIBUTING_THRESHOLD = 0.0   # any improvement beyond organic decay = contributing


def get_trajectory_methodology() -> Dict[str, Any]:
    return {
        "tracked_windows": ["pre_deploy", "t24h", "t72h", "current"],
        "causal_threshold": CAUSAL_THRESHOLD,
        "contributing_threshold": CONTRIBUTING_THRESHOLD,
        "organic_decay_model": (
            "Organic decay is estimated from the recency decay transform over the elapsed "
            "time between the pre-deploy snapshot and the latest post-deploy snapshot."
        ),
        "attribution_caution": (
            "Trajectory attribution is decision support, not proof of sole causality. "
            "Use it with source context, deployment proof, and analyst review."
        ),
    }


def record_snapshot(
    narrative_id: int,
    snapshot_type: str,
    nti_score: Optional[float] = None,
    nti_tier: Optional[str] = None,
    velocity: Optional[float] = None,
    post_count: Optional[int] = None,
    lifecycle_state: Optional[str] = None,
) -> Optional[int]:
    """Record a trajectory snapshot for a narrative.

    Args:
        narrative_id:   generated_narratives.id
        snapshot_type:  'pre_deploy', 't24h', 't72h', or 'current'
        nti_score:      NTI score at this moment (0–100)
        nti_tier:       NTI tier (LOW/MEDIUM/HIGH/CRITICAL)
        velocity:       Narrative velocity multiplier
        post_count:     Posts in most recent cluster
        lifecycle_state: EMERGING/GROWING/PEAK/DECLINING/DORMANT

    Returns:
        Inserted row ID, or None on failure.
    """
    conn = connect()
    try:
        now = datetime.now(timezone.utc).isoformat()
        placeholder = _ph()

        # For 'current' type: overwrite by deleting previous current snapshot
        if snapshot_type == "current":
            execute(
                conn,
                f"DELETE FROM narrative_trajectory WHERE narrative_id={placeholder} AND snapshot_type='current' AND tenant_id={placeholder}",
                (narrative_id, get_tenant_id()),
            )

        execute(
            conn,
            f"""
            INSERT INTO narrative_trajectory
            (narrative_id, snapshot_type, nti_score, nti_tier, velocity,
             post_count, lifecycle_state, recorded_at, tenant_id)
            VALUES ({placeholder},{placeholder},{placeholder},{placeholder},{placeholder},{placeholder},{placeholder},{placeholder},{placeholder})
            """,
            (narrative_id, snapshot_type, nti_score, nti_tier,
             velocity, post_count, lifecycle_state, now, get_tenant_id()),
        )
        conn.commit()
        row = execute(conn, "SELECT last_insert_rowid()").fetchone()
        return row[0] if row else None
    except Exception as exc:
        logger.debug("Trajectory snapshot failed for narrative %s: %s", narrative_id, exc)
        return None
    finally:
        return_connection(conn)


def get_trajectory(narrative_id: int) -> List[Dict[str, Any]]:
    """Return all trajectory snapshots for a narrative, ordered chronologically."""
    conn = connect()
    try:
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT snapshot_type, nti_score, nti_tier, velocity,
                   post_count, lifecycle_state, recorded_at
            FROM narrative_trajectory
            WHERE narrative_id = {placeholder} AND {t_clause}
            ORDER BY recorded_at ASC
            """,
            (narrative_id, *t_params),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Trajectory fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def compute_effectiveness(narrative_id: int) -> Dict[str, Any]:
    """Compute deployment effectiveness for a narrative.

    Compares pre_deploy and latest post-deployment snapshot.
    Applies attribution model to separate intervention effect from organic decay.

    Returns dict with:
        pre_nti, post_nti, nti_delta
        pre_velocity, post_velocity, velocity_delta
        organic_decay_expected
        intervention_effect
        attribution: CAUSAL | CONTRIBUTING | ORGANIC_DECAY | INSUFFICIENT_DATA
    """
    trajectory = get_trajectory(narrative_id)
    if not trajectory:
        return {"attribution": "INSUFFICIENT_DATA", "reason": "No trajectory data"}

    pre = next((s for s in trajectory if s["snapshot_type"] == "pre_deploy"), None)
    # Use most recent post-deploy snapshot
    post_snapshots = [s for s in trajectory if s["snapshot_type"] in ("t24h", "t72h", "current")]
    post = post_snapshots[-1] if post_snapshots else None

    if not pre or not post:
        return {"attribution": "INSUFFICIENT_DATA", "reason": "Missing pre or post snapshot"}

    pre_nti  = _safe_float(pre.get("nti_score"))
    post_nti = _safe_float(post.get("nti_score"))
    pre_vel  = _safe_float(pre.get("velocity"))
    post_vel = _safe_float(post.get("velocity"))

    if pre_nti is None or post_nti is None:
        return {"attribution": "INSUFFICIENT_DATA", "reason": "NTI scores missing"}

    nti_delta = post_nti - pre_nti          # negative = improvement
    vel_delta = (post_vel or 0) - (pre_vel or 0)

    # Estimate organic decay expected over the elapsed time
    try:
        pre_dt  = datetime.fromisoformat(pre["recorded_at"].replace("Z", "+00:00"))
        post_dt = datetime.fromisoformat(post["recorded_at"].replace("Z", "+00:00"))
        hours_elapsed = (post_dt - pre_dt).total_seconds() / 3600.0
    except Exception:
        hours_elapsed = 24.0

    from app.intelligence.nti_transforms import recency_decay_transform
    decay_sig = recency_decay_transform(hours_elapsed)
    decay_mult = decay_sig.normalized   # e.g. 0.9 at 24h = 10% organic decay expected
    organic_decay_expected = pre_nti * (1.0 - decay_mult)
    intervention_effect = (-nti_delta) - organic_decay_expected   # positive = above organic

    if intervention_effect >= CAUSAL_THRESHOLD:
        attribution = "CAUSAL"
    elif intervention_effect >= CONTRIBUTING_THRESHOLD:
        attribution = "CONTRIBUTING"
    elif nti_delta < 0:
        attribution = "ORGANIC_DECAY"
    else:
        attribution = "NEUTRAL_OR_WORSE"

    return {
        "narrative_id":          narrative_id,
        "pre_snapshot_type":     pre["snapshot_type"],
        "post_snapshot_type":    post["snapshot_type"],
        "pre_nti":               round(pre_nti, 2),
        "post_nti":              round(post_nti, 2),
        "nti_delta":             round(nti_delta, 2),
        "pre_velocity":          pre_vel,
        "post_velocity":         post_vel,
        "velocity_delta":        round(vel_delta, 4) if pre_vel is not None and post_vel is not None else None,
        "hours_elapsed":         round(hours_elapsed, 1),
        "organic_decay_expected": round(organic_decay_expected, 2),
        "intervention_effect":   round(intervention_effect, 2),
        "attribution":           attribution,
    }


def collect_pending_snapshots() -> Dict[str, int]:
    """Collect due T+24h and T+72h snapshots for all deployed narratives.

    Called by the pipeline scheduler or a periodic worker.
    Returns counts of snapshots collected.
    """
    conn = connect()
    counts = {"t24h": 0, "t72h": 0}
    now = datetime.now(timezone.utc)

    try:
        # Find narratives with pre_deploy snapshots but missing the timed follow-ups
        placeholder = _ph()
        t_clause, t_params = tenant_clause(placeholder=placeholder)
        rows = execute(
            conn,
            f"""
            SELECT DISTINCT narrative_id, recorded_at
            FROM narrative_trajectory
            WHERE snapshot_type = 'pre_deploy' AND {t_clause}
            """
            ,
            t_params,
        ).fetchall()
    except Exception as exc:
        logger.debug("Pending snapshots query failed: %s", exc)
        return counts
    finally:
        return_connection(conn)

    for row in rows:
        narrative_id = row[0]
        try:
            pre_dt = datetime.fromisoformat(str(row[1]).replace("Z", "+00:00"))
            if pre_dt.tzinfo is None:
                pre_dt = pre_dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue

        for snap_type, hours in SNAPSHOT_WINDOWS.items():
            due_at = pre_dt + timedelta(hours=hours)
            if now < due_at:
                continue  # not due yet

            # Check if already collected
            conn2 = connect()
            try:
                exists = execute(
                    conn2,
                    f"SELECT 1 FROM narrative_trajectory WHERE narrative_id={placeholder} AND snapshot_type={placeholder} AND {t_clause} LIMIT 1",
                    (narrative_id, snap_type, *t_params),
                ).fetchone()
            finally:
                return_connection(conn2)

            if exists:
                continue

            # Collect current NTI + velocity
            try:
                nti_data = _get_current_nti(narrative_id)
                velocity = _get_current_velocity(narrative_id)
                record_snapshot(
                    narrative_id=narrative_id,
                    snapshot_type=snap_type,
                    nti_score=nti_data.get("nti_score"),
                    nti_tier=nti_data.get("tier"),
                    velocity=velocity,
                )
                counts[snap_type] += 1
                logger.info(
                    "Trajectory %s snapshot collected for narrative %s (nti=%.1f)",
                    snap_type, narrative_id, nti_data.get("nti_score") or 0,
                )
            except Exception as exc:
                logger.debug("Trajectory %s collection failed for %s: %s", snap_type, narrative_id, exc)

    if any(counts.values()):
        logger.info("Trajectory collection: %s", counts)
    return counts


def _get_current_nti(narrative_id: int) -> Dict[str, Any]:
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=_ph())
        row = execute(
            conn,
            f"SELECT nti_score, tier FROM nti_scores WHERE narrative_id={_ph()} AND {t_clause} ORDER BY computed_at DESC LIMIT 1",
            (str(narrative_id), *t_params),
        ).fetchone()
        return dict(row) if row else {}
    except Exception:
        return {}
    finally:
        return_connection(conn)


def _get_current_velocity(narrative_id: int) -> Optional[float]:
    try:
        from app.intelligence.narrative_velocity import detect_velocity
        return float(detect_velocity())
    except Exception:
        return None


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except Exception:
        return None


def _ph() -> str:
    return "%s" if is_postgres() else "?"
