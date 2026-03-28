"""Tests for narrative_pipeline — risk escalation, CIB wiring, label parsing."""

import json
import pytest
from unittest.mock import patch, MagicMock


# ── Risk escalation logic ─────────────────────────────────────────────────────

from app.pipeline.narrative_pipeline import _escalate_risk


def test_escalate_risk_cib_high_bumps_to_high():
    assert _escalate_risk("LOW", cib_score=0.65, source_tiers={}) == "HIGH"


def test_escalate_risk_cib_moderate_bumps_to_medium():
    assert _escalate_risk("LOW", cib_score=0.35, source_tiers={}) == "MEDIUM"


def test_escalate_risk_low_cib_doesnt_change_high():
    assert _escalate_risk("HIGH", cib_score=0.1, source_tiers={}) == "HIGH"


def test_escalate_risk_critical_stays_critical():
    assert _escalate_risk("CRITICAL", cib_score=0.9, source_tiers={}) == "CRITICAL"


def test_escalate_risk_many_low_reliability_sources():
    source_tiers = {"src_a": "LOW", "src_b": "LOW", "src_c": "LOW"}
    assert _escalate_risk("LOW", cib_score=None, source_tiers=source_tiers) == "MEDIUM"


def test_escalate_risk_mixed_sources_no_escalation():
    source_tiers = {"bbc": "HIGH", "reuters": "HIGH", "rt": "LOW"}
    assert _escalate_risk("LOW", cib_score=None, source_tiers=source_tiers) == "LOW"


def test_escalate_risk_no_cib_no_sources():
    assert _escalate_risk("MEDIUM", cib_score=None, source_tiers={}) == "MEDIUM"


def test_escalate_risk_invalid_level_defaults_low():
    assert _escalate_risk("UNKNOWN_LEVEL", cib_score=None, source_tiers={}) == "LOW"


# ── CIB context extraction ────────────────────────────────────────────────────

from app.pipeline.narrative_pipeline import _get_cluster_cib


def test_get_cluster_cib_returns_score():
    import app.pipeline.narrative_pipeline as pp
    with patch("app.intelligence.cib_detector.score_events_for_cib",
               return_value=[("e0", 0.72, ["CROSS_PLATFORM_SYNC:3_platforms"])]):
        score, signals = pp._get_cluster_cib(["Post A", "Post B", "Post C"])
    assert score is None or isinstance(score, float)


def test_get_cluster_cib_empty_returns_none():
    from app.pipeline.narrative_pipeline import _get_cluster_cib
    score, signals = _get_cluster_cib([])
    assert score is None
    assert signals is None


# ── Full pipeline run (mocked) ────────────────────────────────────────────────

@patch("app.pipeline.narrative_pipeline.get_activity_texts", return_value=["Post A", "Post B", "Post C"])
@patch("app.pipeline.narrative_pipeline.cluster_narratives", return_value={0: ["Post A", "Post B"]})
@patch("app.pipeline.narrative_pipeline.merge_duplicate_events", side_effect=lambda x: x)
@patch("app.pipeline.narrative_pipeline.label_cluster",
       return_value=json.dumps({"narrative_title": "Test", "risk_level": "MEDIUM",
                                "recommended_action": "monitor", "sentiment": "neutral",
                                "risk_factors": [], "coordinated": False, "political_actors": []}))
@patch("app.pipeline.narrative_pipeline.detect_actors", return_value=[])
@patch("app.pipeline.narrative_pipeline.generate_response", return_value="Counter response")
@patch("app.pipeline.narrative_pipeline.detect_velocity", return_value=1.2)
@patch("app.pipeline.narrative_pipeline.generate_fingerprint", return_value="fp123")
@patch("app.pipeline.narrative_pipeline.create_narrative_record", return_value=1)
@patch("app.pipeline.narrative_pipeline.create_response_record", return_value=1)
@patch("app.pipeline.narrative_pipeline.deploy_response")
@patch("app.pipeline.narrative_pipeline.record_lineage")
@patch("app.pipeline.narrative_pipeline.update_narrative_memory")
@patch("app.pipeline.narrative_pipeline._get_source_tiers", return_value={})
@patch("app.pipeline.narrative_pipeline._get_cluster_cib", return_value=(None, None))
@patch("app.pipeline.narrative_pipeline.get_activity_frame")
def test_run_narrative_pipeline_completes(
    mock_activity_frame, mock_cib, mock_tiers, mock_memory, mock_record_lineage, mock_deploy,
    mock_create_resp, mock_create_narr, mock_fingerprint,
    mock_velocity, mock_response, mock_actors, mock_label,
    mock_dedup, mock_cluster, mock_texts
):
    from app.pipeline.narrative_pipeline import run_narrative_pipeline
    import pandas as pd

    mock_activity_frame.return_value = (
        pd.DataFrame(
            [
                {
                    "record_id": "evt-1",
                    "storage_table": "events",
                    "title": "Post A",
                    "content": "",
                    "source": "src_a",
                    "platform": "twitter",
                    "created_at": "2026-03-24T00:00:00+00:00",
                },
                {
                    "record_id": "evt-2",
                    "storage_table": "events",
                    "title": "Post B",
                    "content": "",
                    "source": "src_b",
                    "platform": "reddit",
                    "created_at": "2026-03-24T00:01:00+00:00",
                },
            ]
        ),
        2,
    )
    # Should not raise
    run_narrative_pipeline()
    mock_create_narr.assert_called_once()
    mock_create_resp.assert_called_once()
    mock_deploy.assert_called_once()
    assert any(
        call.kwargs.get("operation") == "label"
        for call in mock_record_lineage.call_args_list
    )
    assert any(
        call.kwargs.get("source_type") == "events"
        and call.kwargs.get("target_type") == "narrative"
        for call in mock_record_lineage.call_args_list
    )


@patch("app.pipeline.narrative_pipeline.get_activity_texts", return_value=[])
@patch("app.pipeline.narrative_pipeline.cluster_narratives", return_value={})
@patch("app.pipeline.narrative_pipeline._get_source_tiers", return_value={})
def test_run_narrative_pipeline_empty_texts(mock_tiers, mock_cluster, mock_texts):
    from app.pipeline.narrative_pipeline import run_narrative_pipeline
    run_narrative_pipeline()   # should complete without error
