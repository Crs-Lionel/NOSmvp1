"""Narrative propagation analysis — tracks how narratives spread across sources.

Identifies genuine cross-source propagation using temporal windowing:
  - Two events must be within PROPAGATION_WINDOW_HOURS of each other
  - Source must actually differ (ignores same-source consecutive events)
  - Counts propagation edges, not just any source transition

This fixes the original naive implementation that counted every source change
(even days apart) as propagation, producing meaningless results.
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from app.storage.narrative_repository import get_activity_frame

# Only events within this window count as propagation events
PROPAGATION_WINDOW_HOURS = 6


def get_propagation_data() -> pd.DataFrame | None:
    """Return cross-source propagation edges within the temporal window.

    Returns:
        DataFrame with columns [from, to, count, hours_gap] or None if no data.
        Each row represents a source-to-source propagation observed in the data.
    """
    df, _ = get_activity_frame()

    if df is None or df.empty:
        return None

    required = {"source", "created_at"}
    if not required.issubset(df.columns):
        return None

    df = df.copy()
    df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
    df = df.dropna(subset=["created_at", "source"])
    df = df.sort_values("created_at").reset_index(drop=True)

    if len(df) < 2:
        return None

    window = timedelta(hours=PROPAGATION_WINDOW_HOURS)
    propagation_edges: list[dict] = []

    for i in range(len(df) - 1):
        row_a = df.iloc[i]
        row_b = df.iloc[i + 1]

        # Must be different sources
        if row_a["source"] == row_b["source"]:
            continue

        # Must be within the temporal window
        time_gap = row_b["created_at"] - row_a["created_at"]
        if time_gap > window or time_gap.total_seconds() < 0:
            continue

        propagation_edges.append({
            "from": row_a["source"],
            "to": row_b["source"],
            "hours_gap": round(time_gap.total_seconds() / 3600, 2),
        })

    if not propagation_edges:
        return pd.DataFrame(columns=["from", "to", "count", "hours_gap"])

    edges_df = pd.DataFrame(propagation_edges)

    # Aggregate: count how many times each from→to pair was observed
    aggregated = (
        edges_df.groupby(["from", "to"])
        .agg(count=("hours_gap", "count"), hours_gap=("hours_gap", "mean"))
        .reset_index()
        .sort_values("count", ascending=False)
    )

    return aggregated
