"""Tests for response effectiveness tracker."""

import pytest
from app.services.response_effectiveness import (
    _parse_pre_velocity,
    EFFECTIVE_THRESHOLD,
    INEFFECTIVE_THRESHOLD,
    parse_evaluated_status,
)


def test_parse_pre_velocity_valid():
    status = "deployed:pre_velocity=1.2500:at=2026-03-18T10:00:00Z"
    assert abs(_parse_pre_velocity(status) - 1.25) < 0.001


def test_parse_pre_velocity_missing():
    assert _parse_pre_velocity("deployed:some_other_field=5") is None


def test_parse_pre_velocity_bad_format():
    assert _parse_pre_velocity("deployed:pre_velocity=not_a_number:at=now") is None


def test_parse_pre_velocity_empty():
    assert _parse_pre_velocity("") is None


def test_effective_threshold_is_negative():
    assert EFFECTIVE_THRESHOLD < 0


def test_ineffective_threshold_is_positive():
    assert INEFFECTIVE_THRESHOLD > 0


def test_get_effectiveness_summary_returns_dict():
    from unittest.mock import patch, MagicMock
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=MagicMock())
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    with patch("app.services.response_effectiveness.connect") as mock_connect, \
         patch("app.services.response_effectiveness.return_connection"), \
         patch("app.services.response_effectiveness.execute") as mock_execute:
        mock_execute.return_value.fetchall.return_value = [
            {
                "channel": "webhook",
                "reach_estimate": 1000,
                "deployment_status": "evaluated:effective:pre=2.0000:post=0.8000:delta=-1.2000",
                "delivery_proof_json": '{"format_type":"briefing","strategy_id":"rebuttal","normalized_metrics":{"reach_estimate":1000,"engagements":30,"clicks":8,"shares":3}}',
            },
            {
                "channel": "webhook",
                "reach_estimate": 250,
                "deployment_status": "evaluated:neutral:pre=1.0000:post=1.1000:delta=0.1000",
                "delivery_proof_json": '{"format_type":"statement","strategy_id":"clarification","normalized_metrics":{"reach_estimate":250,"engagements":10,"clicks":2,"shares":1}}',
            },
            {
                "channel": "webhook",
                "reach_estimate": 600,
                "deployment_status": "evaluated:ineffective:pre=0.5000:post=1.2000:delta=0.7000",
                "delivery_proof_json": '{"format_type":"faq_sheet","strategy_id":"inoculation","normalized_metrics":{"reach_estimate":600,"engagements":12,"clicks":1,"shares":0}}',
            },
        ]
        mock_connect.return_value = mock_conn

        from app.services.response_effectiveness import get_effectiveness_summary
        result = get_effectiveness_summary()

    assert result["total_evaluated"] == 3
    assert result["effective"] == 1
    assert result["neutral"] == 1
    assert result["ineffective"] == 1
    assert result["effectiveness_rate"] == pytest.approx(1/3, abs=0.01)
    assert result["confidence_label"] == "LOW"
    assert result["maturity"] == "emerging"
    assert isinstance(result["by_channel"], list)
    assert isinstance(result["by_format"], list)
    assert isinstance(result["by_strategy"], list)
    assert result["by_channel"][0]["total_reach"] >= 1000
    assert "avg_engagements" in result["by_channel"][0]
    assert "baseline_comparison" in result
    assert "inferred_contribution" in result


def test_parse_evaluated_status_extracts_fields():
    parsed = parse_evaluated_status("evaluated:effective:pre=2.0000:post=0.8000:delta=-1.2000")
    assert parsed["verdict"] == "effective"
    assert parsed["pre"] == pytest.approx(2.0)
    assert parsed["post"] == pytest.approx(0.8)
    assert parsed["delta"] == pytest.approx(-1.2)
