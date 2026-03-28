from __future__ import annotations

from typing import Any, Dict, List

from app.intelligence.nti import get_nti_score


def get_priority_explanation(narrative_id: str | int) -> Dict[str, Any]:
    score = get_nti_score(str(narrative_id)) or {}
    drivers = list(score.get("drivers") or [])
    top_drivers = []
    for driver in drivers[:3]:
        top_drivers.append(
            {
                "signal": driver.get("signal"),
                "contribution": driver.get("contribution"),
                "description": driver.get("description"),
                "confidence": driver.get("confidence"),
            }
        )

    tier = str(score.get("tier") or "LOW").upper()
    confidence = float(score.get("confidence") or 0.0)
    return {
        "narrative_id": str(narrative_id),
        "nti_score": score.get("nti_score"),
        "tier": tier,
        "confidence": confidence,
        "top_drivers": top_drivers,
        "explanation": _explanation_text(tier, top_drivers),
        "escalation_policy": get_escalation_policy(tier, confidence),
        "missing_signals": score.get("missing_signals") or [],
    }


def get_escalation_policy(tier: str, confidence: float) -> Dict[str, Any]:
    normalized_tier = str(tier or "LOW").upper()
    if normalized_tier == "CRITICAL":
        return {
            "state": "escalate_now",
            "operator_action": "Immediate investigation and response preparation.",
            "approval_urgency": "senior_analyst",
        }
    if normalized_tier == "HIGH":
        return {
            "state": "priority_review",
            "operator_action": "Investigate now and prepare response options.",
            "approval_urgency": "analyst",
        }
    if normalized_tier == "MEDIUM" and confidence >= 0.6:
        return {
            "state": "watch_and_prepare",
            "operator_action": "Monitor closely and prepare escalation if spread accelerates.",
            "approval_urgency": "standard",
        }
    return {
        "state": "monitor",
        "operator_action": "Routine monitoring and watchlist placement.",
        "approval_urgency": "none",
    }


def _explanation_text(tier: str, top_drivers: List[Dict[str, Any]]) -> str:
    if not top_drivers:
        return f"Narrative is currently classified as {tier} with limited driver detail available."
    driver_bits = []
    for driver in top_drivers:
        signal = str(driver.get("signal") or "unknown").replace("_", " ")
        contribution = driver.get("contribution")
        if contribution is not None:
            driver_bits.append(f"{signal} ({float(contribution):+.1f})")
        else:
            driver_bits.append(signal)
    return f"Priority is driven primarily by {', '.join(driver_bits)}."
