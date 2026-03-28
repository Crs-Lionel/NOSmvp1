from __future__ import annotations

from typing import Any, Dict, List

from app.services.channel_fit import get_channel_fit
from app.services.response_safety import analyze_response_asset


TONE_POLICY_PROFILES: Dict[str, Dict[str, str]] = {
    "standard_public": {
        "mission_type": "public_communications",
        "tone": "factual, calm, authoritative",
        "style_guidance": "Avoid overheated rhetoric. Lead with clarity and evidence.",
    },
    "executive_briefing": {
        "mission_type": "executive_briefing",
        "tone": "crisp, decision-oriented, low-drama",
        "style_guidance": "Prioritize implications, urgency, and operator action over flourish.",
    },
    "incident_response": {
        "mission_type": "incident_response",
        "tone": "clear, stabilizing, operational",
        "style_guidance": "Reduce confusion, de-escalate panic, and give immediate direction.",
    },
    "strategic_inoculation": {
        "mission_type": "strategic_communications",
        "tone": "educational, preventive, confidence-building",
        "style_guidance": "Teach pattern recognition and resilience without amplifying hostile frames.",
    },
}


def get_tone_policy_profiles() -> List[Dict[str, str]]:
    return [{"profile_id": profile_id, **profile} for profile_id, profile in TONE_POLICY_PROFILES.items()]


def resolve_tone_profile(mission_type: str | None = None) -> Dict[str, str]:
    if mission_type:
        for profile_id, profile in TONE_POLICY_PROFILES.items():
            if profile["mission_type"] == mission_type or profile_id == mission_type:
                return {"profile_id": profile_id, **profile}
    default = TONE_POLICY_PROFILES["standard_public"]
    return {"profile_id": "standard_public", **default}


def evaluate_generated_asset(
    *,
    content: str,
    format_type: str,
    quality_score: float,
    mission_type: str | None = None,
) -> Dict[str, Any]:
    tone_profile = resolve_tone_profile(mission_type)
    safety = analyze_response_asset(content, format_type)
    channel_fit = get_channel_fit(format_type)
    dimensions = {
        "factuality": round(min(1.0, quality_score + 0.05), 3),
        "clarity": round(quality_score, 3),
        "impact": round(max(0.0, quality_score - 0.05), 3),
        "channel_fit": 1.0 if channel_fit.get("recommended_channels") else 0.4,
        "safety": 0.2 if safety["status"] == "BLOCK_REVIEW" else 0.6 if safety["status"] == "REQUIRES_HUMAN_REVIEW" else 0.95,
    }
    overall = round(sum(dimensions.values()) / len(dimensions), 3)
    return {
        "overall": overall,
        "dimensions": dimensions,
        "tone_profile": tone_profile,
        "channel_fit": channel_fit,
        "safety": safety,
    }
