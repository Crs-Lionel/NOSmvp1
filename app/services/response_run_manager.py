from __future__ import annotations

from typing import Any, Dict, List


ALLOWED_MANAGER_VERDICTS = {"PASS", "REWRITE", "ESCALATE_HUMAN", "REJECT"}
ALLOWED_REWRITE_TARGETS = {
    "strategy_selection",
    "hook_generation",
    "body_generation",
    "cta_generation",
    "format_adaptation",
}


class ResponseRunManagerError(ValueError):
    """Raised when manager-gate evaluation is invalid."""


def validate_manager_gate(
    evaluation: Dict[str, Any] | None,
    diagnosis: Dict[str, Any] | None,
) -> Dict[str, Any]:
    evaluation = dict(evaluation or {})
    diagnosis = dict(diagnosis or {})
    verdict = str(evaluation.get("manager_verdict") or "").strip().upper()
    if verdict not in ALLOWED_MANAGER_VERDICTS:
        raise ResponseRunManagerError(
            "evaluation_gate requires manager_verdict in "
            f"{sorted(ALLOWED_MANAGER_VERDICTS)}"
        )

    reason_codes = _normalize_reason_codes(diagnosis.get("reason_codes"))
    rewrite_target = str(diagnosis.get("rewrite_target") or "").strip()

    if verdict == "REWRITE":
        if not rewrite_target or rewrite_target not in ALLOWED_REWRITE_TARGETS:
            raise ResponseRunManagerError(
                "REWRITE verdict requires diagnosis.rewrite_target in "
                f"{sorted(ALLOWED_REWRITE_TARGETS)}"
            )
        if not reason_codes:
            raise ResponseRunManagerError(
                "REWRITE verdict requires diagnosis.reason_codes"
            )
        diagnosis["rewrite_required"] = True
        evaluation["next_action"] = f"retry:{rewrite_target}"
    elif verdict == "ESCALATE_HUMAN":
        evaluation["next_action"] = "human_review"
    elif verdict == "REJECT":
        evaluation["next_action"] = "reject_run"
    else:
        evaluation["next_action"] = "final_package"

    diagnosis["reason_codes"] = reason_codes
    evaluation["manager_verdict"] = verdict
    return {"evaluation": evaluation, "diagnosis": diagnosis}


def build_rewrite_request(
    *,
    stage_name: str,
    requested_by: str,
    reason_codes: List[str] | None,
    instruction: str | None = None,
    source_stage: str = "evaluation_gate",
) -> Dict[str, Any]:
    normalized_stage = str(stage_name or "").strip()
    if normalized_stage not in ALLOWED_REWRITE_TARGETS:
        raise ResponseRunManagerError(
            f"rewrite target must be one of {sorted(ALLOWED_REWRITE_TARGETS)}"
        )
    normalized_codes = _normalize_reason_codes(reason_codes)
    if not normalized_codes:
        raise ResponseRunManagerError("rewrite requests require at least one reason code")

    return {
        "requested_by": requested_by,
        "source_stage": source_stage,
        "rewrite_target": normalized_stage,
        "reason_codes": normalized_codes,
        "instruction": (instruction or "").strip(),
        "rewrite_required": True,
    }


def _normalize_reason_codes(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        values = [raw]
    else:
        values = list(raw)
    normalized = []
    for value in values:
        text = str(value or "").strip().upper()
        if text and text not in normalized:
            normalized.append(text)
    return normalized
