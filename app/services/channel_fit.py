from __future__ import annotations

from typing import Dict, List

from app.services.response_catalog import RESPONSE_ASSET_TAXONOMY


FORMAT_CHANNEL_FIT: Dict[str, Dict[str, object]] = {
    "social_post": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["social_post"]["channel_support"],
        "avoid_channels": [],
        "guidance": "Fast public response for short-form channels and rapid distribution surfaces.",
    },
    "thread": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["thread"]["channel_support"],
        "avoid_channels": [],
        "guidance": "Use where a multi-part explanatory sequence is supported.",
    },
    "article": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["article"]["channel_support"],
        "avoid_channels": ["twitter"],
        "guidance": "Best for owned channels, formal statements, and longer rebuttals.",
    },
    "briefing": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["briefing"]["channel_support"],
        "avoid_channels": ["twitter", "reddit"],
        "guidance": "Internal briefing asset for analyst, operator, and executive distribution.",
    },
    "image_prompt": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["image_prompt"]["channel_support"],
        "avoid_channels": ["twitter", "reddit"],
        "guidance": "Preparation artifact for downstream image generation, not a direct publish asset.",
    },
    "audio_script": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["audio_script"]["channel_support"],
        "avoid_channels": ["twitter", "reddit"],
        "guidance": "Preparation artifact for voice or broadcast production workflows.",
    },
    "video_script": {
        "recommended_channels": RESPONSE_ASSET_TAXONOMY["video_script"]["channel_support"],
        "avoid_channels": ["twitter", "reddit"],
        "guidance": "Preparation artifact for spokesperson or video production workflows.",
    },
}


def get_channel_fit(format_type: str, available_channels: List[str] | None = None) -> Dict[str, object]:
    fit = FORMAT_CHANNEL_FIT.get(
        str(format_type or "").strip(),
        {
            "recommended_channels": [],
            "avoid_channels": [],
            "guidance": "Review manually for channel fit before deployment.",
        },
    )
    available = list(available_channels or [])
    recommended = list(fit["recommended_channels"])
    avoid = list(fit["avoid_channels"])
    return {
        "format_type": format_type,
        "recommended_channels": recommended,
        "avoid_channels": avoid,
        "ready_recommended_channels": [channel for channel in recommended if channel in available],
        "available_channels": available,
        "guidance": fit["guidance"],
    }
