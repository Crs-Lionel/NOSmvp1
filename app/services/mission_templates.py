from __future__ import annotations

from typing import Any, Dict, List


MISSION_TEMPLATES: List[Dict[str, Any]] = [
    {
        "template_id": "narrative_monitoring",
        "name": "Narrative Monitoring",
        "objective": "Detect and triage emerging narrative risks across monitored sources.",
        "primary_views": ["Command", "Investigate", "System Console"],
        "recommended_outputs": ["briefing", "alert_summary"],
        "status": "supported_today",
    },
    {
        "template_id": "influence_response",
        "name": "Influence Response",
        "objective": "Investigate hostile frames and move approved response assets into governed deployment.",
        "primary_views": ["Investigate", "Respond", "Measure"],
        "recommended_outputs": ["thread", "article", "briefing", "video_script"],
        "status": "supported_today",
    },
    {
        "template_id": "executive_briefings",
        "name": "Executive Briefings",
        "objective": "Package narrative risk, trajectory, and recommended action for leadership consumption.",
        "primary_views": ["Command", "Investigate", "Measure"],
        "recommended_outputs": ["briefing", "email_digest"],
        "status": "supported_today",
    },
    {
        "template_id": "incident_comms_support",
        "name": "Incident Communications Support",
        "objective": "Support incident communications with de-escalatory messaging, approvals, and deployment control.",
        "primary_views": ["Investigate", "Respond", "Measure"],
        "recommended_outputs": ["statement", "social_post", "briefing"],
        "status": "supported_today",
    },
]


OPERATING_PACKAGES: List[Dict[str, Any]] = [
    {
        "package_id": "monitor",
        "name": "Narrative Monitoring",
        "description": "Continuous narrative detection, watchlists, and operator triage.",
    },
    {
        "package_id": "respond",
        "name": "Influence Response",
        "description": "Case-file investigation, AI-assisted response creation, governed approval, and deployment.",
    },
    {
        "package_id": "brief",
        "name": "Executive Briefings",
        "description": "Leadership-facing narrative summaries with provenance and outcome framing.",
    },
    {
        "package_id": "incident",
        "name": "Incident Communications Support",
        "description": "Rapid messaging support for high-risk incidents with de-escalation posture.",
    },
]


def get_mission_templates() -> Dict[str, Any]:
    return {
        "summary": {
            "total_templates": len(MISSION_TEMPLATES),
            "supported_today": sum(1 for item in MISSION_TEMPLATES if item["status"] == "supported_today"),
        },
        "mission_templates": MISSION_TEMPLATES,
        "operating_packages": OPERATING_PACKAGES,
    }
