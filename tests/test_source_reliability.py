"""Tests for source reliability scoring service."""

import pytest
from unittest.mock import patch, MagicMock


def _mock_conn():
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = {"corroborated": 5, "contradicted": 2}
    conn = MagicMock()
    conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    return conn


from app.services.source_reliability import _compute_score, _compute_tier, _format


def test_compute_score_new_source():
    """New source with no data gets prior-based neutral score."""
    score = _compute_score(0, 0)
    # alpha=2, beta=1 → (0+2)/(0+0+2+1) = 2/3 ≈ 0.667
    assert abs(score - 2 / 3) < 0.001


def test_compute_score_high_corroboration():
    score = _compute_score(20, 1)
    assert score >= 0.7


def test_compute_score_low_reliability():
    score = _compute_score(1, 20)
    assert score < 0.45


def test_compute_tier_high():
    assert _compute_tier(0.75) == "HIGH"


def test_compute_tier_medium():
    assert _compute_tier(0.55) == "MEDIUM"


def test_compute_tier_low():
    assert _compute_tier(0.30) == "LOW"


def test_compute_tier_boundary():
    assert _compute_tier(0.70) == "HIGH"
    assert _compute_tier(0.699) == "MEDIUM"
    assert _compute_tier(0.45) == "MEDIUM"
    assert _compute_tier(0.449) == "LOW"


def test_format_row():
    row = {
        "source": "bbc_rss",
        "total_published": 100,
        "corroborated": 80,
        "contradicted": 5,
        "reliability_score": 0.92,
        "reliability_tier": "HIGH",
        "avg_amplification": 3.2,
        "updated_at": "2026-03-18T10:00:00Z",
    }
    result = _format(row)
    assert result["source"] == "bbc_rss"
    assert result["reliability_tier"] == "HIGH"
    assert result["reliability_score"] == 0.92
    assert result["corroborated"] == 80
