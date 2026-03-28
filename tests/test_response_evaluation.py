import json

from app.services.response_evaluation import evaluate_response_asset


def test_response_evaluation_reports_grounding_and_risk(monkeypatch):
    monkeypatch.setattr(
        "app.services.response_evaluation.get_format_by_id",
        lambda format_id: {
            "id": format_id,
            "narrative_id": 12,
            "format_type": "statement",
            "content": "This reduced incidents by 63% yesterday.",
            "word_count": 6,
            "quality_score": 0.8,
            "strategy_id": "rebuttal",
            "generation_trace_json": json.dumps(
                {
                    "source_grounding": {"post_sample_count": 0},
                    "hallucination_risk": "HIGH",
                }
            ),
        },
    )
    monkeypatch.setattr(
        "app.services.response_evaluation.export_lineage_report",
        lambda **kwargs: {
            "edge_count": 2,
            "chain": [
                {"operation": "generate", "source_type": "narrative"},
                {"operation": "generate", "source_type": "response"},
            ],
        },
    )

    result = evaluate_response_asset(99)

    assert result["format_id"] == 99
    assert result["grounding_count"] == 0
    assert result["hallucination_risk"] == "HIGH"
    assert result["claim_profile"]["numeric_claims"] >= 1
    assert result["lineage"]["edge_count"] == 2
    assert "narrative" in result["lineage"]["source_types"]
    assert "Block for analyst verification" in result["review_guidance"]


def test_response_evaluation_optionally_includes_model_verification(monkeypatch):
    monkeypatch.setattr(
        "app.services.response_evaluation.get_format_by_id",
        lambda format_id: {
            "id": format_id,
            "narrative_id": 17,
            "format_type": "briefing",
            "content": "Officials confirmed two verified checkpoints and one unresolved claim.",
            "word_count": 10,
            "quality_score": 0.75,
            "strategy_id": "clarification",
            "generation_trace_json": json.dumps(
                {
                    "source_grounding": {"post_sample_count": 2},
                }
            ),
        },
    )
    monkeypatch.setattr(
        "app.services.response_evaluation.export_lineage_report",
        lambda **kwargs: {"edge_count": 1, "chain": [{"operation": "generate", "source_type": "narrative"}]},
    )
    monkeypatch.setattr(
        "app.services.response_evaluation.verify_response_asset_model",
        lambda **kwargs: {
            "available": True,
            "mode": "model_reviewed",
            "status": "OK",
            "verdict": "VERIFIED_ENOUGH",
            "confidence": "MEDIUM",
            "rationale": "Most claims are grounded in the provided evidence set.",
            "evidence_gap": "One claim still needs a secondary source.",
            "unsupported_claims": ["one unresolved claim"],
        },
    )

    result = evaluate_response_asset(17, include_model_verification=True)

    assert result["model_verification"]["available"] is True
    assert result["model_verification"]["verdict"] == "VERIFIED_ENOUGH"
    assert "secondary source" in result["model_verification"]["evidence_gap"]
