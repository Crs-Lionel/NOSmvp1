"""Node Authentication — certificate-based identity for control plane interactions.

Every control plane request (register, heartbeat, upgrade, rollback) from a peer
node MUST carry three headers:

    X-NOS-Node-Id   : node_id (SHA-256 fingerprint of public key)
    X-NOS-Timestamp : ISO-8601 UTC timestamp (request freshness, ±5 min window)
    X-NOS-Signature : base64url-encoded PKCS1v15/SHA-256 signature of:
                      f"{node_id}:{timestamp}:{body_sha256}"

Verification flow:
  1. Timestamp freshness check (replay protection).
  2. Look up stored cert for node_id in node_certificates (if known peer).
     For first-time registration the cert is in the request body.
  3. Verify signature against the cert's public key.

Self-node: this node signs its own outbound control plane requests using its
NodeIdentity private key (app.services.node_identity).

Design:
  - No PKI / CA dependency — all self-signed certs, verified by fingerprint.
  - Air-gap compatible — no external calls.
  - Stub-identity nodes (no cryptography package) are flagged as TIER_UNTRUSTED
    but not blocked — they can still register; trust tier remains unverified.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from datetime import datetime, timezone, timedelta
from typing import Any

from app.services.logger import get_logger

logger = get_logger("node_auth")

_TIMESTAMP_TOLERANCE_SECONDS = 300  # 5 minutes


# ── Signature creation (outbound requests) ────────────────────────────────────

def sign_request(
    node_id: str,
    body_bytes: bytes,
    private_key_pem: str,
) -> dict[str, str]:
    """Return the three auth headers for an outbound control plane request.

    Returns:
        {
            "X-NOS-Node-Id":   ...,
            "X-NOS-Timestamp": ...,
            "X-NOS-Signature": ...,
        }
    """
    timestamp = datetime.now(timezone.utc).isoformat()
    body_hash = hashlib.sha256(body_bytes).hexdigest()
    message   = f"{node_id}:{timestamp}:{body_hash}".encode()

    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding as _padding
        key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
        raw_sig = key.sign(message, _padding.PKCS1v15(), hashes.SHA256())
        signature = base64.urlsafe_b64encode(raw_sig).decode()
    except ImportError:
        # Stub identity — send empty signature, receiver will mark as UNTRUSTED
        signature = ""
    except Exception as exc:
        raise RuntimeError(f"Node request signing failed: {exc}") from exc

    return {
        "X-NOS-Node-Id":   node_id,
        "X-NOS-Timestamp": timestamp,
        "X-NOS-Signature": signature,
    }


# ── Signature verification (inbound requests) ────────────────────────────────

def _check_freshness(timestamp_str: str) -> bool:
    """Return True if the timestamp is within the tolerance window."""
    try:
        ts = datetime.fromisoformat(timestamp_str)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        delta = abs((datetime.now(timezone.utc) - ts).total_seconds())
        return delta <= _TIMESTAMP_TOLERANCE_SECONDS
    except Exception:
        return False


def _load_cert_pem_from_db(node_id: str) -> str | None:
    """Load the stored cert PEM for a node from node_certificates."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()
        row = execute(
            conn,
            "SELECT cert_pem FROM node_certificates WHERE node_id=? AND active=1",
            (node_id,),
        ).fetchone()
        if not row:
            return None
        return row[0] if isinstance(row, (list, tuple)) else row["cert_pem"]
    except Exception:
        return None


def _verify_signature_with_cert(
    node_id: str,
    timestamp: str,
    body_bytes: bytes,
    signature_b64: str,
    cert_pem: str,
) -> bool:
    """Verify the PKCS1v15/SHA-256 signature against a PEM certificate."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding as _padding
        body_hash = hashlib.sha256(body_bytes).hexdigest()
        message   = f"{node_id}:{timestamp}:{body_hash}".encode()
        raw_sig   = base64.urlsafe_b64decode(signature_b64 + "==")
        cert      = x509.load_pem_x509_certificate(cert_pem.encode())
        cert.public_key().verify(raw_sig, message, _padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False


class NodeAuthResult:
    __slots__ = ("ok", "node_id", "trust_tier", "reason")

    def __init__(self, ok: bool, node_id: str = "", trust_tier: int = 3, reason: str = ""):
        self.ok         = ok
        self.node_id    = node_id
        self.trust_tier = trust_tier
        self.reason     = reason

    def __repr__(self) -> str:
        return f"NodeAuthResult(ok={self.ok}, node_id={self.node_id[:16]!r}, reason={self.reason!r})"


def verify_node_request(
    node_id: str,
    timestamp: str,
    signature: str,
    body_bytes: bytes,
    cert_pem: str | None = None,   # provided for first-time registration
) -> NodeAuthResult:
    """Verify an inbound control plane request from a peer node.

    Args:
        node_id:    From X-NOS-Node-Id header.
        timestamp:  From X-NOS-Timestamp header.
        signature:  From X-NOS-Signature header (base64url).
        body_bytes: Raw request body bytes.
        cert_pem:   Cert from request body (registration only). If None,
                    loaded from the DB for known nodes.

    Returns NodeAuthResult with ok=True if the request is authentic.
    """
    # 1. Basic sanity
    if not node_id or not timestamp:
        return NodeAuthResult(ok=False, reason="missing-headers")

    # 2. Freshness (replay protection)
    if not _check_freshness(timestamp):
        return NodeAuthResult(ok=False, node_id=node_id, reason="stale-timestamp")

    # 3. Verify node is not compromised
    try:
        from app.storage.deployment_registry import get_node, TIER_COMPROMISED
        node_row = get_node(node_id)
        if node_row and node_row.get("trust_tier") == TIER_COMPROMISED:
            logger.warning("Blocked request from compromised node: %s", node_id[:16])
            return NodeAuthResult(ok=False, node_id=node_id, trust_tier=TIER_COMPROMISED,
                                  reason="node-compromised")
    except Exception:
        pass

    # 4. Empty signature → stub identity, downgrade to UNTRUSTED but allow through
    if not signature:
        logger.warning("Stub (unsigned) request from node=%s — TIER_UNTRUSTED", node_id[:16])
        return NodeAuthResult(ok=True, node_id=node_id, trust_tier=3, reason="stub-unsigned")

    # 5. Resolve cert PEM
    resolved_cert = cert_pem or _load_cert_pem_from_db(node_id)
    if not resolved_cert:
        # Unknown node with a signature but no stored cert — allow as UNTRUSTED
        logger.warning("No cert found for node=%s — cannot verify signature", node_id[:16])
        return NodeAuthResult(ok=True, node_id=node_id, trust_tier=3, reason="cert-not-found")

    # 6. Verify fingerprint matches node_id
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization as _ser
        cert      = x509.load_pem_x509_certificate(resolved_cert.encode())
        pub_der   = cert.public_key().public_bytes(
            _ser.Encoding.DER, _ser.PublicFormat.SubjectPublicKeyInfo
        )
        expected_fp = hashlib.sha256(pub_der).hexdigest()
        if expected_fp != node_id:
            logger.warning(
                "Cert fingerprint mismatch: node_id=%s expected_fp=%s",
                node_id[:16], expected_fp[:16],
            )
            return NodeAuthResult(ok=False, node_id=node_id, reason="fingerprint-mismatch")
    except ImportError:
        pass  # cryptography not available; skip fingerprint check

    # 7. Verify signature
    if not _verify_signature_with_cert(node_id, timestamp, body_bytes, signature, resolved_cert):
        logger.warning("Signature verification FAILED: node=%s", node_id[:16])
        return NodeAuthResult(ok=False, node_id=node_id, reason="invalid-signature")

    logger.debug("Node authenticated: %s", node_id[:16])
    return NodeAuthResult(ok=True, node_id=node_id, trust_tier=1, reason="verified")


# ── FastAPI dependency ─────────────────────────────────────────────────────────

def node_auth_dep():
    """FastAPI dependency that verifies the NOS node identity headers.

    Raises HTTP 401 if authentication fails.
    Returns NodeAuthResult on success.

    Usage:
        @app.post("/api/v1/control/register")
        def register(request: Request, body: ..., auth: NodeAuthResult = Depends(node_auth_dep())):
    """
    from fastapi import Depends, HTTPException, Request

    async def _dep(request: Request) -> NodeAuthResult:
        node_id   = request.headers.get("X-NOS-Node-Id", "")
        timestamp = request.headers.get("X-NOS-Timestamp", "")
        signature = request.headers.get("X-NOS-Signature", "")
        body      = await request.body()

        result = verify_node_request(node_id, timestamp, signature, body)
        if not result.ok:
            raise HTTPException(status_code=401, detail=f"Node auth failed: {result.reason}")
        return result

    return _dep
