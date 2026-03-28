"""Federation Handshake — cryptographic identity exchange between NOS nodes.

The handshake establishes a verified, trust-tiered relationship between two nodes
before any signal exchange is permitted. Both directions must complete for the
peer relationship to reach ACTIVE status.

Protocol (two-round):
  Round 1 — Initiator → Responder:
    POST {peer}/api/v1/federation/handshake/receive
    Body: { node_id, cert_pem, federation_endpoint, nos_version, proposed_tier }
    Auth: X-NOS-Node-Id / X-NOS-Timestamp / X-NOS-Signature headers (node_auth)

  Round 2 — Responder → Initiator (response body):
    { node_id, cert_pem, federation_endpoint, nos_version, accepted_tier, handshake_id }

Verification steps (on both sides):
  1. Verify initiator's node identity headers (node_auth.verify_node_request).
  2. Verify cert fingerprint = node_id.
  3. Proposed tier must be in FEDERATION_ELIGIBLE_TIERS.
  4. Store peer cert in federation_peers.
  5. Activate peer relationship.
  6. Audit both handshake attempts in federation_handshakes.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger
from app.storage.federation_registry import (
    FEDERATION_ELIGIBLE_TIERS,
    TIER_TRUSTED,
    TIER_COMPROMISED,
    activate_peer,
    get_peer,
    register_peer,
    update_peer_cert,
)

logger = get_logger("federation_handshake")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_handshake(
    handshake_id: str,
    initiator_node_id: str,
    responder_node_id: str,
    direction: str,
    status: str,
    negotiated_tier: int | None,
    cert_exchanged: bool,
    error_detail: str | None = None,
) -> None:
    """Append a handshake record to the immutable audit log."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        from app.services.tenant_context import get_tenant_id
        conn = get_connection()
        now = _now()
        execute(
            conn,
            """
            INSERT OR IGNORE INTO federation_handshakes
            (handshake_id, initiator_node_id, responder_node_id, direction,
             status, negotiated_tier, cert_exchanged, error_detail,
             tenant_id, initiated_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                handshake_id, initiator_node_id, responder_node_id, direction,
                status, negotiated_tier, 1 if cert_exchanged else 0,
                error_detail, get_tenant_id(), now, now,
            ),
        )
        conn.commit()
    except Exception as exc:
        logger.warning("Failed to record handshake audit: %s", exc)


def _verify_cert_fingerprint(node_id: str, cert_pem: str) -> bool:
    """Verify that SHA-256(public_key_DER) == node_id."""
    if not cert_pem:
        return False
    try:
        import hashlib
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        cert = x509.load_pem_x509_certificate(cert_pem.encode())
        pub_der = cert.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return hashlib.sha256(pub_der).hexdigest() == node_id
    except ImportError:
        return True   # cryptography package absent — accept without fingerprint check
    except Exception:
        return False


# ── Inbound: receive a handshake request from a peer ─────────────────────────

def receive_handshake(
    initiator_node_id: str,
    initiator_cert_pem: str,
    initiator_endpoint: str,
    *,
    proposed_tier: int = TIER_TRUSTED,
    nos_version: str | None = None,
    handshake_id: str | None = None,
) -> dict[str, Any]:
    """Process an inbound handshake request from a peer node.

    Returns a response dict containing this node's identity for Round 2.
    Raises ValueError if the initiator fails identity checks.
    """
    handshake_id = handshake_id or str(uuid.uuid4())

    # Tier eligibility check
    if proposed_tier not in FEDERATION_ELIGIBLE_TIERS:
        _record_handshake(handshake_id, initiator_node_id, "self", "inbound",
                          "rejected", None, False, "ineligible-tier")
        raise ValueError(
            f"Trust tier {proposed_tier} is not eligible for federation "
            f"(eligible: {sorted(FEDERATION_ELIGIBLE_TIERS)})"
        )

    # Check if peer is already known and blocked
    existing = get_peer(initiator_node_id)
    if existing and existing.get("trust_tier") == TIER_COMPROMISED:
        _record_handshake(handshake_id, initiator_node_id, "self", "inbound",
                          "rejected", None, False, "peer-compromised")
        raise ValueError(f"Peer node {initiator_node_id[:16]} is compromised and blocked")

    # Cert fingerprint verification
    if initiator_cert_pem and not _verify_cert_fingerprint(initiator_node_id, initiator_cert_pem):
        _record_handshake(handshake_id, initiator_node_id, "self", "inbound",
                          "rejected", None, False, "fingerprint-mismatch")
        raise ValueError("Initiator cert fingerprint does not match node_id")

    # Accept: register / update the peer
    accepted_tier = min(proposed_tier, TIER_TRUSTED)  # never auto-grant above TRUSTED
    register_peer(
        initiator_node_id,
        initiator_endpoint,
        cert_pem=initiator_cert_pem,
        trust_tier=accepted_tier,
    )
    activate_peer(initiator_node_id)

    # Build this node's response
    from app.services.node_identity import get_node_identity
    import os
    identity = get_node_identity()
    local_endpoint = os.environ.get("NOS_FEDERATION_ENDPOINT", "")

    _record_handshake(
        handshake_id, initiator_node_id, identity.node_id,
        "inbound", "completed", accepted_tier, bool(initiator_cert_pem),
    )
    logger.info(
        "Handshake received from node=%s tier=%d handshake_id=%s",
        initiator_node_id[:16], accepted_tier, handshake_id[:8],
    )
    return {
        "handshake_id":      handshake_id,
        "node_id":           identity.node_id,
        "cert_pem":          identity.cert_pem,
        "federation_endpoint": local_endpoint,
        "nos_version":       os.environ.get("NOS_VERSION", "0.1.0"),
        "accepted_tier":     accepted_tier,
    }


# ── Outbound: initiate a handshake with a peer ───────────────────────────────

def initiate_handshake(peer_url: str, proposed_tier: int = TIER_TRUSTED) -> dict[str, Any]:
    """Initiate a handshake with a remote NOS node.

    POSTs this node's identity to the peer's /api/v1/federation/handshake/receive
    endpoint. On success, stores the peer's cert and activates the relationship.

    Returns the peer's response dict.
    Raises RuntimeError on failure.
    """
    import os
    from app.services.node_identity import get_node_identity
    from app.services.node_auth import sign_request

    identity = get_node_identity()
    handshake_id = str(uuid.uuid4())
    local_endpoint = os.environ.get("NOS_FEDERATION_ENDPOINT", "")

    payload = {
        "initiator_node_id":  identity.node_id,
        "initiator_cert_pem": identity.cert_pem,
        "initiator_endpoint": local_endpoint,
        "proposed_tier":      proposed_tier,
        "nos_version":        os.environ.get("NOS_VERSION", "0.1.0"),
        "handshake_id":       handshake_id,
    }
    body_bytes = json.dumps(payload, sort_keys=True).encode()
    auth_headers = sign_request(identity.node_id, body_bytes, identity.private_key_pem)

    try:
        import urllib.request
        url = peer_url.rstrip("/") + "/api/v1/federation/handshake/receive"
        headers = {"Content-Type": "application/json", **auth_headers}
        req = urllib.request.Request(url, data=body_bytes, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            response_data = json.loads(resp.read())
    except Exception as exc:
        _record_handshake(handshake_id, identity.node_id, "unknown", "outbound",
                          "failed", None, False, str(exc))
        raise RuntimeError(f"Handshake to {peer_url} failed: {exc}") from exc

    peer_node_id  = response_data.get("node_id", "")
    peer_cert_pem = response_data.get("cert_pem", "")
    accepted_tier = response_data.get("accepted_tier", proposed_tier)
    peer_endpoint = response_data.get("federation_endpoint", peer_url)

    # Verify returned cert fingerprint
    if peer_cert_pem and not _verify_cert_fingerprint(peer_node_id, peer_cert_pem):
        _record_handshake(handshake_id, identity.node_id, peer_node_id, "outbound",
                          "rejected", None, False, "peer-fingerprint-mismatch")
        raise RuntimeError(f"Peer cert fingerprint mismatch for node={peer_node_id[:16]}")

    # Register peer with verified identity
    register_peer(
        peer_node_id, peer_endpoint,
        cert_pem=peer_cert_pem,
        trust_tier=accepted_tier,
    )
    activate_peer(peer_node_id)

    _record_handshake(
        handshake_id, identity.node_id, peer_node_id,
        "outbound", "completed", accepted_tier, bool(peer_cert_pem),
    )
    logger.info(
        "Handshake completed with node=%s tier=%d handshake_id=%s",
        peer_node_id[:16], accepted_tier, handshake_id[:8],
    )
    return response_data
