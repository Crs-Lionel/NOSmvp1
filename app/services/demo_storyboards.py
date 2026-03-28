from __future__ import annotations

from typing import Any, Dict, List


def get_demo_storyboards() -> Dict[str, Any]:
    storyboards: List[Dict[str, Any]] = [
        {
            "storyboard": "Command story",
            "operator_mode": "Executive",
            "presentation_mode": True,
            "selected_narrative_rule": "highest_risk_active_narrative",
            "purpose": "Show the decision surface and immediate operator direction.",
            "capture_targets": [
                "workflow navigation and breadcrumbs",
                "command summary cards",
                "top threats",
                "selected narrative trust and status",
            ],
            "required_signals": ["top_threats", "nti_scores", "pipeline_health"],
        },
        {
            "storyboard": "Investigation story",
            "operator_mode": "Analyst",
            "presentation_mode": True,
            "selected_narrative_rule": "narrative_with_propagation_actor_and_source_coverage",
            "purpose": "Show a full narrative case file with evidence and linkage.",
            "capture_targets": [
                "case file summary",
                "timeline and mutation summary",
                "actor and source linkage",
                "annotations and saved snapshots",
            ],
            "required_signals": ["source_provenance", "propagation", "actors"],
        },
        {
            "storyboard": "Response story",
            "operator_mode": "Analyst",
            "presentation_mode": True,
            "selected_narrative_rule": "narrative_with_generated_assets_and_ready_channel",
            "purpose": "Show governed anti-narrative creation and approval workflow.",
            "capture_targets": [
                "response workspace summary",
                "approval queue",
                "deployment readiness",
                "governance and review markers",
            ],
            "required_signals": ["generated_assets", "approval_queue", "deployment_channels"],
        },
        {
            "storyboard": "Outcome story",
            "operator_mode": "Executive",
            "presentation_mode": True,
            "selected_narrative_rule": "narrative_with_deployments_and_trajectory",
            "purpose": "Show measurable impact and next-step guidance.",
            "capture_targets": [
                "outcome review",
                "response effectiveness summary",
                "NTI trajectory",
                "baseline comparison and next-step guidance",
            ],
            "required_signals": ["deployments", "trajectory", "effectiveness"],
        },
        {
            "storyboard": "System story",
            "operator_mode": "Admin",
            "presentation_mode": True,
            "selected_narrative_rule": "none",
            "purpose": "Show operational readiness, trust, and platform governance.",
            "capture_targets": [
                "system metrics",
                "source readiness scorecards",
                "trust scorecards",
                "deployment capability and readiness",
            ],
            "required_signals": ["system_metrics", "source_scorecards", "trust_scorecards"],
        },
    ]
    return {
        "summary": {
            "storyboard_count": len(storyboards),
            "presentation_modes": sorted({item["operator_mode"] for item in storyboards}),
        },
        "storyboards": storyboards,
    }
