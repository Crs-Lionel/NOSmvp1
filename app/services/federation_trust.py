"""Federation Trust Enforcement — tier-based gateway for all federation operations.

Every federation action (publish, receive, handshake) passes through this layer.
Trust tiers define what each peer node is permitted to do:

    Tier 0  (AUTHORITY)  — full participant: publish + receive all signal types
    Tier 1  (TRUSTED)    — full participant: publish + receive all signal types
    Tier 2  (OBSERVER)   — receive-only: cannot publish, can receive signals
    Tier 3  (UNTRUSTED)  — blocked: no federation participation
    Tier -1 (COMPROMISED)— hard block: all interactions rejected

Additionally, per-peer allowed_signal_types constrains which signal types
a specific peer may exchange regardless of tier.

This module is the single choke-point: no federation code bypasses this.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.logger import get_logger
from app.storage.federation_registry import (
    FEDERATION_ELIGIBLE_TIERS,
    TIER_AUTHORITY,
    TIER_TRUSTED,
    TIER_OBSERVER,
    TIER_COMPROMISED,
    get_peer,
)

logger = get_logger("federation_trust")

# Signal types that any tier may exchange (subject to per-peer config)
PERMITTED_SIGNAL_TYPES = {"NTI_SCORE", "ACTOR_RISK", "NARRATIVE_FINGERPRINT"}


@dataclass
class TrustCheckResult:
    permitted: bool
    reason:    str
    tier:      int = -1


def check_peer_eligibility(node_id: str) -> TrustCheckResult:
    """Check whether a peer node is eligible for any federation activity."""
    peer = get_peer(node_id)
    if not peer:
        return TrustCheckResult(False, "peer-not-registered")

    tier   = peer.get("trust_tier", TIER_COMPROMISED)
    status = peer.get("status", "blocked")

    if tier == TIER_COMPROMISED or status == "blocked":
        logger.warning("Federation BLOCKED: node=%s (compromised/blocked)", node_id[:16])
        return TrustCheckResult(False, "peer-compromised-or-blocked", tier)

    if tier not in FEDERATION_ELIGIBLE_TIERS:
        return TrustCheckResult(False, f"tier-{tier}-not-eligible", tier)

    if status == "pending":
        return TrustCheckResult(False, "handshake-not-completed", tier)

    return TrustCheckResult(True, "eligible", tier)


def check_can_publish(node_id: str, signal_type: str) -> TrustCheckResult:
    """Check whether this peer is allowed to publish (send) a signal to us.

    OBSERVER (Tier 2) cannot publish — they can only receive.
    """
    base = check_peer_eligibility(node_id)
    if not base.permitted:
        return base

    tier = base.tier
    if tier == TIER_OBSERVER:
        return TrustCheckResult(False, "observer-cannot-publish", tier)

    return _check_signal_type(node_id, signal_type, tier)


def check_can_receive(node_id: str, signal_type: str) -> TrustCheckResult:
    """Check whether we can send a signal to this peer (they are allowed to receive).

    All eligible tiers can receive.
    """
    base = check_peer_eligibility(node_id)
    if not base.permitted:
        return base
    return _check_signal_type(node_id, signal_type, base.tier)


def _check_signal_type(node_id: str, signal_type: str, tier: int) -> TrustCheckResult:
    """Validate signal_type against doctrine-permitted types and per-peer config."""
    if signal_type not in PERMITTED_SIGNAL_TYPES:
        logger.warning(
            "Federation BLOCKED: node=%s signal_type=%s not in doctrine-permitted types",
            node_id[:16], signal_type,
        )
        return TrustCheckResult(False, f"signal-type-not-permitted:{signal_type}", tier)

    # Per-peer allowed_signal_types
    peer = get_peer(node_id)
    if peer:
        allowed_raw = peer.get("allowed_signal_types", "")
        if allowed_raw:
            allowed = {s.strip() for s in allowed_raw.split(",")}
            if signal_type not in allowed:
                return TrustCheckResult(
                    False, f"signal-type-not-allowed-for-peer:{signal_type}", tier
                )

    return TrustCheckResult(True, "permitted", tier)


def assert_no_raw_content(payload: dict[str, Any]) -> None:
    """Raise ValueError if payload contains raw content fields.

    Doctrine: raw content NEVER crosses federation boundaries.
    """
    forbidden = {"content", "raw_content", "text", "body", "html", "article", "full_text"}
    present = forbidden & set(payload.keys())
    if present:
        raise ValueError(
            f"Federation payload contains forbidden raw content fields: {sorted(present)}. "
            f"Only scored signals and metadata may cross instance boundaries."
        )
