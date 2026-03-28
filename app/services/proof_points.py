from __future__ import annotations

from typing import Any, Dict

from app.services.claims_registry import get_claims_registry
from app.services.response_effectiveness import get_effectiveness_summary
from app.services.runtime_capabilities import get_runtime_capabilities


def get_proof_points() -> Dict[str, Any]:
    capabilities = get_runtime_capabilities()
    effectiveness = get_effectiveness_summary()
    claims = get_claims_registry()
    catalog = capabilities.get("catalog_summary", {})
    return {
        "capability_proof": {
            "supported_sources": catalog.get("supported_sources", 0),
            "experimental_sources": catalog.get("experimental_sources", 0),
            "ready_sources": catalog.get("ready_sources", 0),
            "deployment_channels_ready": catalog.get("deployment_channels_ready", 0),
        },
        "measurement_proof": {
            "evaluated_deployments": effectiveness.get("total_evaluated", 0),
            "effectiveness_rate": effectiveness.get("effectiveness_rate", 0.0),
            "confidence_label": effectiveness.get("confidence_label", "INSUFFICIENT"),
            "baseline_comparison": effectiveness.get("baseline_comparison", {}),
        },
        "claims_proof": {
            "can_claim_now": claims.get("summary", {}).get("can_claim_now", 0),
            "needs_validation": claims.get("summary", {}).get("can_claim_after_validation", 0),
            "do_not_claim": claims.get("summary", {}).get("do_not_claim", 0),
        },
    }
