from __future__ import annotations

from typing import Any, Dict, List


STAGE_CONTRACTS: List[Dict[str, Any]] = [
    {
        "stage_name": "research_pack",
        "stage_order": 1,
        "max_retries": 1,
        "required_output_keys": ["narrative", "response_strategy", "evidence"],
        "description": "Compile the grounding set before any generation starts.",
    },
    {
        "stage_name": "strategy_selection",
        "stage_order": 2,
        "max_retries": 2,
        "required_output_keys": ["strategy_id", "objective"],
        "description": "Lock the response strategy and mission framing.",
    },
    {
        "stage_name": "hook_generation",
        "stage_order": 3,
        "max_retries": 3,
        "required_output_keys": ["hooks"],
        "description": "Generate opening hooks backed by the research pack.",
    },
    {
        "stage_name": "body_generation",
        "stage_order": 4,
        "max_retries": 3,
        "required_output_keys": ["body_blocks"],
        "description": "Generate the main evidence-led body of the response.",
    },
    {
        "stage_name": "cta_generation",
        "stage_order": 5,
        "max_retries": 3,
        "required_output_keys": ["cta_options"],
        "description": "Generate the closing action framing and CTA set.",
    },
    {
        "stage_name": "format_adaptation",
        "stage_order": 6,
        "max_retries": 2,
        "required_output_keys": ["formats"],
        "description": "Adapt the approved response framing into deployable formats.",
    },
    {
        "stage_name": "evaluation_gate",
        "stage_order": 7,
        "max_retries": 2,
        "required_output_keys": ["manager_verdict"],
        "description": "Apply manager/evaluator review before final packaging.",
    },
    {
        "stage_name": "final_package",
        "stage_order": 8,
        "max_retries": 1,
        "required_output_keys": ["approved_package"],
        "description": "Assemble the final package ready for approval and deployment.",
    },
]


def get_stage_registry() -> Dict[str, Any]:
    return {
        "summary": {
            "stage_count": len(STAGE_CONTRACTS),
            "max_stage_order": max(item["stage_order"] for item in STAGE_CONTRACTS),
        },
        "stages": STAGE_CONTRACTS,
    }


def get_stage_contract(stage_name: str) -> Dict[str, Any]:
    normalized = str(stage_name or "").strip()
    for contract in STAGE_CONTRACTS:
        if contract["stage_name"] == normalized:
            return contract
    return {}


def previous_stage_name(stage_name: str) -> str | None:
    contract = get_stage_contract(stage_name)
    if not contract:
        return None
    prior_order = int(contract["stage_order"]) - 1
    if prior_order < 1:
        return None
    for candidate in STAGE_CONTRACTS:
        if int(candidate["stage_order"]) == prior_order:
            return candidate["stage_name"]
    return None
