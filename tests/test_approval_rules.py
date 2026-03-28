from app.services.approval_rules import evaluate_approval_rules


def _base_record(**overrides):
    record = {
        "id": 101,
        "narrative_id": 55,
        "approval_status": "PENDING",
        "risk_level": "HIGH",
        "quality_score": 0.91,
        "factual_review_status": "READY_FOR_REVIEW",
        "expired_at": None,
        "strategy_id": "rebuttal",
        "version": 0,
    }
    record.update(overrides)
    return record


def test_approval_rules_allow_ready_asset():
    result = evaluate_approval_rules(
        _base_record(),
        action="approve",
        analyst_id="chief.arch",
        note="Looks ready for release.",
    )

    assert result["allow"] is True
    assert result["failed_rules"] == []


def test_approval_rules_block_low_quality_asset():
    result = evaluate_approval_rules(
        _base_record(quality_score=0.41),
        action="approve",
        analyst_id="chief.arch",
    )

    assert result["allow"] is False
    assert any(rule["id"] == "minimum_quality_score" for rule in result["failed_rules"])


def test_approval_rules_block_factual_review_failure():
    result = evaluate_approval_rules(
        _base_record(factual_review_status="BLOCK_REVIEW"),
        action="approve",
        analyst_id="chief.arch",
    )

    assert result["allow"] is False
    assert any(rule["id"] == "factual_review_not_blocked" for rule in result["failed_rules"])


def test_approval_rules_require_note_for_critical_assets():
    result = evaluate_approval_rules(
        _base_record(risk_level="CRITICAL"),
        action="approve",
        analyst_id="chief.arch",
        note="",
    )

    assert result["allow"] is False
    assert any(rule["id"] == "critical_requires_note" for rule in result["failed_rules"])
