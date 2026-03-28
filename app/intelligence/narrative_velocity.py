"""Narrative velocity — measures rate of narrative activity vs rolling baseline.

Returns a multiplier (float):
  1.0 = baseline (same rate as prior hour)
  2.0 = 2× baseline (acceleration)
  0.5 = half baseline (deceleration)
  0.0 = no activity this hour

Always returns a ratio, never a raw count. Returns 1.0 (neutral baseline)
when there is no prior-hour data — avoids the unit inconsistency of
returning a raw event count as if it were a velocity ratio.

Per-narrative velocity:
    Pass narrative_id to scope the measurement to events linked to that
    specific narrative cluster. Without narrative_id the global activity
    frame is used (all narratives combined).
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import pandas as pd

from app.storage.narrative_repository import get_activity_frame


def detect_velocity(narrative_id: Optional[int] = None) -> float:
    """Compute narrative velocity as current-hour / prior-hour event ratio.

    Args:
        narrative_id: If provided, compute velocity only for events belonging
                      to this narrative cluster. If None, uses global activity.

    Returns:
        float: Velocity multiplier. 1.0 = baseline. 0.0 = no activity.
    """
    if narrative_id is not None:
        return _detect_narrative_velocity(narrative_id)
    return _detect_global_velocity()


def _detect_global_velocity() -> float:
    """Compute velocity across all narratives (original behavior)."""
    df, _ = get_activity_frame()

    if df is None or len(df) == 0 or "created_at" not in df.columns:
        return 1.0

    df = df.copy()
    df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
    df = df.dropna(subset=["created_at"])

    if len(df) == 0:
        return 1.0

    return _ratio_from_frame(df)


def _detect_narrative_velocity(narrative_id: int) -> float:
    """Compute velocity for events linked to a specific narrative cluster."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import read_sql_query

        conn = get_connection()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
        df = read_sql_query(
            conn,
            """
            SELECT e.created_at
            FROM narrative_events e
            JOIN narrative_event_links l ON l.event_id = e.event_id
            WHERE l.narrative_id = ?
              AND e.created_at >= ?
            """,
            (narrative_id, cutoff.isoformat()),
        )

        if df is None or df.empty or "created_at" not in df.columns:
            return 1.0

        df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
        df = df.dropna(subset=["created_at"])
        return _ratio_from_frame(df)

    except Exception:
        # Fallback to global velocity if per-narrative query fails
        return _detect_global_velocity()


def _ratio_from_frame(df: pd.DataFrame) -> float:
    """Compute current-hour / prior-hour ratio from a DataFrame with created_at."""
    now = datetime.now(timezone.utc)
    last_hour = df[df["created_at"] > now - timedelta(hours=1)]
    prev_hour = df[
        (df["created_at"] > now - timedelta(hours=2)) &
        (df["created_at"] <= now - timedelta(hours=1))
    ]

    # No prior data — return neutral baseline
    if len(prev_hour) == 0:
        return 1.0

    if len(last_hour) == 0:
        return 0.0

    return round(len(last_hour) / len(prev_hour), 2)
