"""Federation Topology — network graph of this node and all known peers.

Produces a topology view for the API and dashboard:
  - This node as the hub with its identity and tier
  - All registered federation peers with their trust tiers and status
  - Summary statistics: active peers by tier, last signal times

Used by GET /api/v1/federation/topology.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger

logger = get_logger("federation_topology")


def get_topology() -> dict[str, Any]:
    """Return the full federation topology view for this node.

    Never raises — returns a degraded view on error.
    """
    try:
        from app.services.node_identity import get_node_identity
        from app.storage.deployment_registry import get_fleet_health
        from app.storage.federation_registry import list_peers, TIER_AUTHORITY, TIER_TRUSTED, TIER_OBSERVER

        identity = get_node_identity()
        import os
        local_node = {
            "node_id":   identity.node_id,
            "node_name": os.environ.get("NOS_NODE_NAME", "local"),
            "role":      "hub" if not os.environ.get("HUB_URL") else "node",
            "environment": identity.environment,
            "nos_version": os.environ.get("NOS_VERSION", "unknown"),
        }

        peers = list_peers()

        # Tier summary
        by_tier: dict[str, int] = {}
        for p in peers:
            tier_label = {
                TIER_AUTHORITY: "authority",
                TIER_TRUSTED:   "trusted",
                TIER_OBSERVER:  "observer",
            }.get(p.get("trust_tier", -1), "unknown")
            by_tier[tier_label] = by_tier.get(tier_label, 0) + 1

        active_peers = [p for p in peers if p.get("status") == "active"]

        # Recent signal activity
        from app.storage.federation_registry import get_signal_log
        recent_signals = get_signal_log(limit=10)

        return {
            "local_node":    local_node,
            "peers":         peers,
            "summary": {
                "total_peers":   len(peers),
                "active_peers":  len(active_peers),
                "by_tier":       by_tier,
            },
            "recent_signals":  recent_signals,
            "generated_at":    datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.warning("Topology generation failed: %s", exc)
        return {
            "local_node":   {},
            "peers":        [],
            "summary":      {"total_peers": 0, "active_peers": 0, "by_tier": {}},
            "recent_signals": [],
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "error":        str(exc),
        }
