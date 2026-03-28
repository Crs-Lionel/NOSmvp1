"""Tests for narrative_velocity — velocity multiplier correctness."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pandas as pd
import pytest

from app.intelligence.narrative_velocity import detect_velocity


def _make_df(events: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(events)


def _ts(offset_minutes: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=offset_minutes)


# ── Empty / missing data ───────────────────────────────────────────────────────

def test_returns_baseline_on_empty_df():
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(None, None)):
        assert detect_velocity() == 1.0


def test_returns_baseline_on_no_created_at_column():
    df = pd.DataFrame([{"source": "reddit"}])
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        assert detect_velocity() == 1.0


def test_returns_baseline_on_no_prior_hour_data():
    """Only events in the last hour — no prior-hour baseline. Must return 1.0, not a raw count."""
    rows = [{"source": "twitter", "created_at": _ts(30)} for _ in range(10)]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        result = detect_velocity()
    assert result == 1.0, f"Expected 1.0 (neutral baseline), got {result} (raw count leak)"


def test_returns_zero_when_current_hour_empty_and_prior_exists():
    """Prior-hour data exists but current hour has no events → velocity = 0.0."""
    rows = [{"source": "reddit", "created_at": _ts(90)} for _ in range(5)]
    df = _make_df(rows)
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        result = detect_velocity()
    assert result == 0.0


# ── Ratio correctness ──────────────────────────────────────────────────────────

def test_velocity_2x_when_double_the_events():
    """Current hour has 2× the events of prior hour → multiplier = 2.0."""
    prior = [{"source": "twitter", "created_at": _ts(90)} for _ in range(5)]
    current = [{"source": "twitter", "created_at": _ts(30)} for _ in range(10)]
    df = _make_df(prior + current)
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        result = detect_velocity()
    assert result == pytest.approx(2.0, rel=0.05)


def test_velocity_0_5x_when_half_the_events():
    """Current hour has half the events of prior hour → multiplier = 0.5."""
    prior = [{"source": "reddit", "created_at": _ts(90)} for _ in range(10)]
    current = [{"source": "reddit", "created_at": _ts(20)} for _ in range(5)]
    df = _make_df(prior + current)
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        result = detect_velocity()
    assert result == pytest.approx(0.5, rel=0.05)


def test_velocity_1x_when_equal_events():
    """Same event count in both windows → multiplier = 1.0."""
    prior = [{"source": "hackernews", "created_at": _ts(90)} for _ in range(8)]
    current = [{"source": "hackernews", "created_at": _ts(10)} for _ in range(8)]
    df = _make_df(prior + current)
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        result = detect_velocity()
    assert result == pytest.approx(1.0, rel=0.05)


def test_result_is_float_not_int():
    prior = [{"source": "twitter", "created_at": _ts(90)} for _ in range(3)]
    current = [{"source": "twitter", "created_at": _ts(20)} for _ in range(1)]
    df = _make_df(prior + current)
    with patch("app.intelligence.narrative_velocity.get_activity_frame", return_value=(df, None)):
        result = detect_velocity()
    assert isinstance(result, float)
