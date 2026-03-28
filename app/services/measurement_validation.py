from __future__ import annotations

from typing import Any, Dict, List


def get_measurement_validation_plan() -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = [
        {
            "check_id": "window_maturity",
            "name": "Window Maturity",
            "purpose": "Confirm enough post-deployment time has elapsed before interpreting outcomes.",
        },
        {
            "check_id": "baseline_comparison",
            "name": "Baseline Comparison",
            "purpose": "Compare outcomes against a neutral baseline before inferring positive contribution.",
        },
        {
            "check_id": "sample_size",
            "name": "Sample Size Threshold",
            "purpose": "Require enough evaluated deployments before promoting directional learning to stronger claims.",
        },
        {
            "check_id": "channel_consistency",
            "name": "Channel Consistency",
            "purpose": "Check whether observed effects are isolated to one channel or repeat across channel groups.",
        },
        {
            "check_id": "strategy_consistency",
            "name": "Strategy Consistency",
            "purpose": "Compare whether one response strategy materially outperforms others over repeated runs.",
        },
    ]
    return {
        "owner": "Chief Architecture",
        "status": "internal_validation_active",
        "checks": checks,
        "claim_use_rule": (
            "Use these checks to separate observed change from tentative contribution. "
            "Do not promote attribution claims publicly without passing this validation plan."
        ),
    }
