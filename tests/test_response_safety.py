from app.services.response_safety import analyze_response_asset


def test_response_safety_flags_low_grounding_numeric_claims():
    result = analyze_response_asset(
        "This reduced incidents by 63% across all channels.",
        "statement",
        grounding_count=0,
    )
    assert result["status"] == "BLOCK_REVIEW"
    assert "insufficient_source_grounding" in result["warnings"]
    assert "numeric_claim_requires_grounding" in result["warnings"]
    assert result["hallucination_risk"] == "HIGH"


def test_response_safety_allows_grounded_short_asset():
    result = analyze_response_asset(
        "Analysts should clarify the verified timeline and cite the original sources.",
        "briefing",
        grounding_count=3,
    )
    assert result["status"] in {"CLEAR_FOR_ANALYST_REVIEW", "REQUIRES_HUMAN_REVIEW"}
    assert "insufficient_source_grounding" not in result["warnings"]
    assert result["hallucination_risk"] in {"MINIMAL", "LOW"}
