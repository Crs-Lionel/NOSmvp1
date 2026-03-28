from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.storage.policy_repository import (
    DECISION_ALLOW,
    DECISION_DENY,
    get_active_policy,
    record_policy_decision,
)

POLICY_RESPONSE_APPROVAL = "response_approval"

DEFAULT_APPROVAL_POLICY = {
    "rules": [
        {
            "id": "analyst_required",
            "description": "Analyst identity must be provided for governed actions.",
            "actions": ["approve", "reject", "request_edit"],
            "predicate": "analyst_present",
            "enforcement": "require",
        },
        {
            "id": "status_allows_approval",
            "description": "Only pending or edit-requested assets may be approved.",
            "actions": ["approve"],
            "predicate": "status_in",
            "params": {"allowed": ["PENDING", "EDIT_REQUESTED"]},
            "enforcement": "require",
        },
        {
            "id": "asset_not_expired",
            "description": "Expired assets cannot be approved.",
            "actions": ["approve"],
            "predicate": "not_expired",
            "enforcement": "require",
        },
        {
            "id": "minimum_quality_score",
            "description": "Approval requires baseline content quality.",
            "actions": ["approve"],
            "predicate": "min_quality",
            "params": {"min": 0.6},
            "enforcement": "require",
        },
        {
            "id": "factual_review_not_blocked",
            "description": "Assets blocked by factual review cannot be approved.",
            "actions": ["approve"],
            "predicate": "factual_status_not_in",
            "params": {"blocked": ["BLOCK_REVIEW", "FAILED", "REJECTED"]},
            "enforcement": "require",
        },
        {
            "id": "critical_requires_note",
            "description": "Critical-risk approvals require an analyst note.",
            "actions": ["approve"],
            "risk_levels": ["CRITICAL"],
            "predicate": "note_present",
            "enforcement": "require",
        },
        {
            "id": "strategy_declared",
            "description": "Strategy metadata should be present before release.",
            "actions": ["approve"],
            "predicate": "field_present",
            "params": {"field": "strategy_id"},
            "enforcement": "warn",
        },
    ]
}


@dataclass
class ApprovalPolicyBlockedError(RuntimeError):
    evaluation: dict[str, Any]

    def __post_init__(self) -> None:
        failed = self.evaluation.get("failed_rules") or []
        reasons = ", ".join(rule.get("id", "unknown") for rule in failed) or "policy"
        super().__init__(f"Approval blocked by policy: {reasons}")


def evaluate_approval_rules(
    record: dict[str, Any],
    *,
    action: str,
    analyst_id: str = "",
    note: str = "",
    record_audit: bool = False,
) -> dict[str, Any]:
    policy = _load_policy()
    normalized_action = str(action or "").strip().lower() or "approve"
    context = {
        "action": normalized_action,
        "analyst_id": str(analyst_id or "").strip(),
        "note": str(note or "").strip(),
        "approval_status": str(record.get("approval_status") or "").upper(),
        "risk_level": str(record.get("risk_level") or "").upper(),
        "quality_score": _coerce_float(record.get("quality_score")),
        "factual_review_status": str(record.get("factual_review_status") or "").upper(),
        "expired_at": record.get("expired_at"),
        "strategy_id": record.get("strategy_id"),
    }

    passed_rules: list[dict[str, Any]] = []
    failed_rules: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for rule in policy["rules"]:
        if not _rule_applies(rule, context):
            continue
        passed, reason = _evaluate_predicate(rule, context)
        result = {
            "id": rule["id"],
            "description": rule.get("description", ""),
            "predicate": rule["predicate"],
            "enforcement": rule.get("enforcement", "require"),
            "passed": passed,
            "reason": reason,
        }
        if passed:
            passed_rules.append(result)
        elif result["enforcement"] == "warn":
            warnings.append(result)
        else:
            failed_rules.append(result)

    allow = not failed_rules
    evaluation = {
        "allow": allow,
        "action": normalized_action,
        "policy_id": policy["policy_id"],
        "policy_source": policy["source"],
        "summary": "approval-ready" if allow else "approval-blocked",
        "context": {
            "format_id": record.get("id"),
            "narrative_id": record.get("narrative_id"),
            "risk_level": context["risk_level"],
            "approval_status": context["approval_status"],
            "quality_score": context["quality_score"],
            "factual_review_status": context["factual_review_status"],
        },
        "passed_rules": passed_rules,
        "failed_rules": failed_rules,
        "warnings": warnings,
    }

    if record_audit:
        _record_evaluation_audit(evaluation, record=record, analyst_id=context["analyst_id"])

    return evaluation


def _load_policy() -> dict[str, Any]:
    try:
        active = get_active_policy(POLICY_RESPONSE_APPROVAL)
    except Exception:
        active = None
    if active and isinstance(active.get("content"), dict):
        rules = active["content"].get("rules")
        if isinstance(rules, list) and rules:
            return {
                "policy_id": active.get("policy_id") or f"default:{POLICY_RESPONSE_APPROVAL}",
                "source": "bundle",
                "rules": rules,
            }
    return {
        "policy_id": f"default:{POLICY_RESPONSE_APPROVAL}",
        "source": "default",
        "rules": list(DEFAULT_APPROVAL_POLICY["rules"]),
    }


def _rule_applies(rule: dict[str, Any], context: dict[str, Any]) -> bool:
    actions = [str(item).strip().lower() for item in rule.get("actions", []) if str(item).strip()]
    if actions and context["action"] not in actions:
        return False
    risk_levels = [str(item).strip().upper() for item in rule.get("risk_levels", []) if str(item).strip()]
    if risk_levels and context["risk_level"] not in risk_levels:
        return False
    return True


def _evaluate_predicate(rule: dict[str, Any], context: dict[str, Any]) -> tuple[bool, str]:
    predicate = rule.get("predicate")
    params = rule.get("params") or {}
    if predicate == "analyst_present":
        passed = bool(context["analyst_id"])
        return passed, "analyst present" if passed else "analyst_id is required"
    if predicate == "status_in":
        allowed = {str(item).upper() for item in params.get("allowed", [])}
        passed = context["approval_status"] in allowed
        return passed, f"status={context['approval_status']}" if passed else f"status {context['approval_status']} not in {sorted(allowed)}"
    if predicate == "not_expired":
        passed = not bool(context["expired_at"])
        return passed, "asset active" if passed else f"expired at {context['expired_at']}"
    if predicate == "min_quality":
        minimum = _coerce_float(params.get("min"), fallback=0.0)
        score = context["quality_score"]
        passed = score >= minimum
        return passed, f"quality {score:.2f} >= {minimum:.2f}" if passed else f"quality {score:.2f} below {minimum:.2f}"
    if predicate == "factual_status_not_in":
        blocked = {str(item).upper() for item in params.get("blocked", [])}
        status = context["factual_review_status"]
        passed = status not in blocked
        return passed, f"factual status {status}" if passed else f"factual status {status} is blocked"
    if predicate == "note_present":
        passed = bool(context["note"])
        return passed, "note present" if passed else "analyst note is required"
    if predicate == "field_present":
        field = str(params.get("field") or "").strip()
        passed = bool(field and context.get(field))
        return passed, f"{field} present" if passed else f"{field} is missing"
    return True, f"unknown predicate {predicate} ignored"


def _coerce_float(value: Any, *, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _record_evaluation_audit(
    evaluation: dict[str, Any],
    *,
    record: dict[str, Any],
    analyst_id: str,
) -> None:
    payload = {
        "format_id": record.get("id"),
        "narrative_id": record.get("narrative_id"),
        "version": record.get("version"),
        "action": evaluation.get("action"),
        "failed_rule_ids": [item.get("id") for item in evaluation.get("failed_rules", [])],
        "warning_rule_ids": [item.get("id") for item in evaluation.get("warnings", [])],
    }
    input_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    record_policy_decision(
        policy_id=str(evaluation.get("policy_id") or f"default:{POLICY_RESPONSE_APPROVAL}"),
        policy_type=POLICY_RESPONSE_APPROVAL,
        decision=DECISION_ALLOW if evaluation.get("allow") else DECISION_DENY,
        input_hash=input_hash,
        actor_id=analyst_id or None,
        actor_role="analyst" if analyst_id else None,
        resource="content_format",
        action=str(evaluation.get("action") or "approve"),
        reason=str(evaluation.get("summary") or ""),
    )
