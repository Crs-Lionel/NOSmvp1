from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import yaml


def get_claims_registry() -> Dict[str, Any]:
    registry = _load_registry()
    claims = list(registry.get("claims", []))
    summary = {
        "total_claims": len(claims),
        "can_claim_now": sum(1 for claim in claims if claim.get("status") == "can_claim_now"),
        "can_claim_after_validation": sum(
            1 for claim in claims if claim.get("status") == "can_claim_after_validation"
        ),
        "do_not_claim": sum(1 for claim in claims if claim.get("status") == "do_not_claim"),
    }
    return {
        "owner": registry.get("owner", "Chief Architecture"),
        "review_cadence": registry.get("review_cadence", "quarterly"),
        "approval_policy": registry.get("approval_policy", {}),
        "summary": summary,
        "claims": claims,
    }


def _load_registry() -> Dict[str, Any]:
    path = Path(__file__).resolve().parent.parent / "config" / "claims_registry.yaml"
    with path.open("r", encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle) or {}
    loaded.setdefault("claims", [])
    return loaded
