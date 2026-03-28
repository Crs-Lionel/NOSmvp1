"""Narrative campaign detection — lifecycle classification and risk aggregation.

Wraps campaign_tracker.py with a clean pipeline-facing API.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.intelligence.campaign_tracker import (
    NarrativeRecord,
    attribute_narrative,
    detect_campaigns,
    get_active_campaigns,
    run_campaign_detection,
)
from app.services.logger import get_logger

logger = get_logger("narrative_campaigns")


def run_campaign_analysis(days_back: int = 30) -> Dict[str, Any]:
    """Run full campaign detection cycle and return summary.

    Called from purge_worker or on-demand via API. Loads recent narratives,
    groups them into campaigns, persists profiles, returns summary stats.
    """
    return run_campaign_detection(days_back=days_back)


def get_campaign_threat_summary() -> Dict[str, Any]:
    """Return active/emerging campaigns for dashboard and alerting."""
    campaigns = get_active_campaigns(limit=10)
    if not campaigns:
        return {"active_campaigns": 0, "top_threat": None, "campaigns": []}

    return {
        "active_campaigns": len(campaigns),
        "top_threat": campaigns[0] if campaigns else None,
        "has_critical": any(c.get("risk_tier") == "CRITICAL" for c in campaigns),
        "campaigns": campaigns,
    }


def attribute_to_campaign(
    fingerprint: str,
    actors: List[str],
    recent_narratives: List[NarrativeRecord],
) -> Optional[str]:
    """Attempt to attribute a narrative to an existing campaign.

    Returns attribution string if matched, None if standalone.
    """
    return attribute_narrative(fingerprint, actors, recent_narratives)
