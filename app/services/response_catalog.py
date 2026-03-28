from __future__ import annotations

from typing import Any, Dict, List


RESPONSE_ASSET_TAXONOMY: Dict[str, Dict[str, Any]] = {
    "short_post": {
        "display_name": "Short Post",
        "asset_class": "text_direct_publish",
        "delivery_type": "direct_publish",
        "operator_value": "ultra-compact corrective post for fast-moving channels",
        "status": "supported",
        "channel_support": ["twitter", "reddit", "webhook"],
    },
    "social_post": {
        "display_name": "Social Post",
        "asset_class": "text_direct_publish",
        "delivery_type": "direct_publish",
        "operator_value": "fast public rebuttal for short-form channels",
        "status": "supported",
        "channel_support": ["twitter", "reddit", "webhook"],
    },
    "thread": {
        "display_name": "Thread",
        "asset_class": "text_direct_publish",
        "delivery_type": "direct_publish",
        "operator_value": "multi-part explanatory response for narrative rebuttal",
        "status": "supported",
        "channel_support": ["twitter", "reddit", "webhook"],
    },
    "statement": {
        "display_name": "Official Statement",
        "asset_class": "text_long_form",
        "delivery_type": "direct_publish",
        "operator_value": "formal response for owned channels, press desks, or spokesperson workflows",
        "status": "supported",
        "channel_support": ["webhook"],
    },
    "article": {
        "display_name": "Article / Statement",
        "asset_class": "text_long_form",
        "delivery_type": "direct_publish",
        "operator_value": "owned-channel or formal statement response",
        "status": "supported",
        "channel_support": ["webhook", "reddit"],
    },
    "faq_sheet": {
        "display_name": "FAQ Sheet",
        "asset_class": "briefing_asset",
        "delivery_type": "briefing_delivery",
        "operator_value": "clarification package for operators, spokespeople, or support teams",
        "status": "supported",
        "channel_support": ["webhook"],
    },
    "briefing": {
        "display_name": "Internal Briefing",
        "asset_class": "briefing_asset",
        "delivery_type": "briefing_delivery",
        "operator_value": "internal analyst and executive briefing package",
        "status": "supported",
        "channel_support": ["webhook"],
    },
    "image_prompt": {
        "display_name": "Image Prompt",
        "asset_class": "creative_brief",
        "delivery_type": "production_brief",
        "operator_value": "visual asset generation brief for image workflows",
        "status": "supported",
        "channel_support": ["webhook"],
    },
    "audio_script": {
        "display_name": "Audio Script",
        "asset_class": "creative_brief",
        "delivery_type": "production_brief",
        "operator_value": "voice or broadcast production script",
        "status": "supported",
        "channel_support": ["webhook"],
    },
    "video_script": {
        "display_name": "Video Script",
        "asset_class": "creative_brief",
        "delivery_type": "production_brief",
        "operator_value": "spokesperson or video production workflow brief",
        "status": "supported",
        "channel_support": ["webhook"],
    },
}


RESPONSE_STRATEGY_TEMPLATES: Dict[str, Dict[str, str]] = {
    "rebuttal": {
        "objective": "Directly counter false or misleading claims with grounded evidence.",
        "tone_profile": "factual, assertive, concise",
        "best_for": "clear misinformation or fabricated allegations",
    },
    "reframing": {
        "objective": "Shift the audience toward a stronger factual interpretation without amplifying the hostile frame.",
        "tone_profile": "calm, contextual, confidence-building",
        "best_for": "contested narratives where context is missing or distorted",
    },
    "inoculation": {
        "objective": "Prepare the audience to recognize and resist predictable future manipulations.",
        "tone_profile": "educational, preventive, plain-language",
        "best_for": "repeat campaigns and expected mutation patterns",
    },
    "clarification": {
        "objective": "Resolve ambiguity and answer the most likely operator or public questions.",
        "tone_profile": "clear, explanatory, non-combative",
        "best_for": "confused information environments and rumor correction",
    },
    "escalation_dampening": {
        "objective": "Reduce outrage velocity and prevent a narrative from hardening into crisis escalation.",
        "tone_profile": "steady, de-escalatory, authoritative",
        "best_for": "emotionally charged or conflict-accelerating narratives",
    },
}


def get_response_catalog() -> Dict[str, Any]:
    assets = []
    for format_type, metadata in RESPONSE_ASSET_TAXONOMY.items():
        assets.append({"format_type": format_type, **metadata})

    strategies = []
    for strategy_id, metadata in RESPONSE_STRATEGY_TEMPLATES.items():
        strategies.append({"strategy_id": strategy_id, **metadata})

    return {
        "summary": {
            "total_formats": len(assets),
            "direct_publish_formats": sum(1 for asset in assets if asset["delivery_type"] == "direct_publish"),
            "production_brief_formats": sum(1 for asset in assets if asset["delivery_type"] == "production_brief"),
            "briefing_formats": sum(1 for asset in assets if asset["delivery_type"] == "briefing_delivery"),
            "strategy_templates": len(strategies),
        },
        "formats": assets,
        "strategy_templates": strategies,
    }


def get_strategy_template(strategy_id: str) -> Dict[str, str]:
    return RESPONSE_STRATEGY_TEMPLATES.get(
        str(strategy_id or "").strip(),
        {
            "objective": "Review manually before use.",
            "tone_profile": "analyst_defined",
            "best_for": "custom response strategy",
        },
    )
