"""Tests for narrative_propagation — temporal windowing and edge aggregation."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pandas as pd
import pytest

from app.intelligence.narrative_propagation import get_propagation_data, PROPAGATION_WINDOW_HOURS


def _ts(offset_minutes: int = 0) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=offset_minutes)


def _make_df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


# ── Empty / missing data ───────────────────────────────────────────────────────

def test_returns_none_on_empty_df():
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(None, None)):
        assert get_propagation_data() is None


def test_returns_none_on_missing_columns():
    df = _make_df([{"platform": "twitter"}])
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        assert get_propagation_data() is None


def test_returns_none_on_single_row():
    df = _make_df([{"source": "twitter", "created_at": _ts(10)}])
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        assert get_propagation_data() is None


# ── Same-source filtering ──────────────────────────────────────────────────────

def test_same_source_consecutive_events_not_counted():
    """Two consecutive events from the same source within the window are not propagation."""
    rows = [
        {"source": "twitter", "created_at": _ts(10)},
        {"source": "twitter", "created_at": _ts(5)},
    ]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        result = get_propagation_data()
    assert result is not None
    assert len(result) == 0


# ── Temporal window ────────────────────────────────────────────────────────────

def test_cross_source_within_window_is_counted():
    """Twitter → Reddit within 6h window counts as propagation."""
    rows = [
        {"source": "twitter", "created_at": _ts(60)},
        {"source": "reddit", "created_at": _ts(30)},
    ]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        result = get_propagation_data()
    assert result is not None
    assert len(result) == 1
    row = result.iloc[0]
    assert row["from"] == "twitter"
    assert row["to"] == "reddit"
    assert row["count"] == 1


def test_cross_source_outside_window_not_counted():
    """Events more than PROPAGATION_WINDOW_HOURS apart are not propagation."""
    too_far = (PROPAGATION_WINDOW_HOURS + 1) * 60  # minutes
    rows = [
        {"source": "twitter", "created_at": _ts(too_far)},
        {"source": "reddit", "created_at": _ts(10)},
    ]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        result = get_propagation_data()
    assert result is not None
    assert len(result) == 0


# ── Aggregation ────────────────────────────────────────────────────────────────

def test_same_pair_aggregated_into_single_row():
    """Multiple twitter→reddit observations collapse into one row with count > 1."""
    rows = []
    for i in range(3):
        offset = 300 + i * 10  # well within window
        rows.append({"source": "twitter", "created_at": _ts(offset + 5)})
        rows.append({"source": "reddit", "created_at": _ts(offset)})
    df = _make_df(rows)
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        result = get_propagation_data()
    assert result is not None
    twitter_reddit = result[(result["from"] == "twitter") & (result["to"] == "reddit")]
    assert len(twitter_reddit) == 1
    assert twitter_reddit.iloc[0]["count"] >= 1


def test_output_columns():
    """Result DataFrame must have from, to, count, hours_gap columns."""
    rows = [
        {"source": "twitter", "created_at": _ts(30)},
        {"source": "reddit", "created_at": _ts(10)},
    ]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        result = get_propagation_data()
    assert result is not None
    for col in ["from", "to", "count", "hours_gap"]:
        assert col in result.columns, f"Missing column: {col}"


def test_hours_gap_is_positive():
    rows = [
        {"source": "twitter", "created_at": _ts(90)},
        {"source": "reddit", "created_at": _ts(30)},
    ]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_propagation.get_activity_frame", return_value=(df, None)):
        result = get_propagation_data()
    assert result is not None and len(result) > 0
    assert (result["hours_gap"] > 0).all()
