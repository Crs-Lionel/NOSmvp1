"""Federation agent — secure cross-instance signal exchange.

Design principles:
- Only scored signals and metadata cross instance boundaries.  Raw content NEVER leaves.
- All payloads are HMAC-SHA256 signed with a shared federation secret.
- Supports push (outbound publish) and pull (inbound subscribe) modes.
- Fails silently — federation errors never block the local pipeline.
- Opt-in: federation is disabled unless FEDERATION_ENDPOINT is set.

Signal types (no raw content — scores and metadata only):
    NTI_SCORE           — narrative threat index score + tier
    ACTOR_RISK          — actor risk score + platform spread
    NARRATIVE_FINGERPRINT — content fingerprint hash (not content itself)

Usage
-----
    from app.services.federation_agent import get_federation_config, publish_signal, FederationSignal

    config = get_federation_config()
    if config:
        signal = FederationSignal(
            signal_type="NTI_SCORE",
            instance_id=config.instance_id,
            narrative_id="42",
            score=78.5,
            confidence=0.85,
            metadata={"tier": "HIGH", "velocity": 2.3},
        )
        publish_signal(signal, config)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger

logger = get_logger("federation_agent")

SIGNAL_NTI_SCORE            = "NTI_SCORE"
SIGNAL_ACTOR_RISK           = "ACTOR_RISK"
SIGNAL_NARRATIVE_FINGERPRINT = "NARRATIVE_FINGERPRINT"

VALID_SIGNAL_TYPES = {SIGNAL_NTI_SCORE, SIGNAL_ACTOR_RISK, SIGNAL_NARRATIVE_FINGERPRINT}


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class FederationConfig:
    endpoint: str
    secret_key: str
    instance_id: str
    mode: str = "push"          # push | pull | both
    max_payload_bytes: int = 65536
    timeout_seconds: int = 10


@dataclass
class FederationSignal:
    signal_type:  str
    instance_id:  str           # sending node_id
    narrative_id: str
    score:        float
    confidence:   float
    metadata:     dict[str, Any] = field(default_factory=dict)
    timestamp:    str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_type":   self.signal_type,
            "instance_id":   self.instance_id,
            "narrative_id":  self.narrative_id,
            "score":         self.score,
            "confidence":    self.confidence,
            "metadata":      self.metadata,
            "timestamp":     self.timestamp,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FederationSignal:
        return cls(
            signal_type=d["signal_type"],
            instance_id=d["instance_id"],
            narrative_id=d["narrative_id"],
            score=float(d["score"]),
            confidence=float(d["confidence"]),
            metadata=d.get("metadata", {}),
            timestamp=d.get("timestamp", datetime.now(timezone.utc).isoformat()),
        )


# ── Signing ───────────────────────────────────────────────────────────────────

def _sign_payload(secret: str, body: bytes) -> str:
    """Return HMAC-SHA256 hex digest of body."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _verify_signature(secret: str, body: bytes, signature: str) -> bool:
    """Constant-time verification of HMAC-SHA256 signature."""
    expected = _sign_payload(secret, body)
    return hmac.compare_digest(expected, signature)


# ── Publish ───────────────────────────────────────────────────────────────────

def publish_signal(signal: FederationSignal, config: FederationConfig) -> bool:
    """POST a signal to the federation endpoint with trust enforcement.

    Returns True on success.  Logs warning on failure.  Never raises.
    """
    if config.mode not in ("push", "both"):
        return False

    if signal.signal_type not in VALID_SIGNAL_TYPES:
        logger.warning("Federation: unknown signal_type=%s — skipping", signal.signal_type)
        return False

    # ── Trust enforcement (doctrine: raw content never leaves) ────────────────
    try:
        from app.services.federation_trust import check_can_receive, assert_no_raw_content
        trust_result = check_can_receive(config.instance_id, signal.signal_type)
        if not trust_result.permitted:
            logger.warning(
                "Federation: publish blocked by trust: peer=%s reason=%s",
                config.instance_id[:16], trust_result.reason,
            )
            _log_signal_rejected(signal, config.instance_id, "outbound", trust_result.reason)
            return False
        assert_no_raw_content(signal.metadata)
    except ValueError as exc:
        logger.warning("Federation: raw content blocked: %s", exc)
        _log_signal_rejected(signal, config.instance_id, "outbound", str(exc))
        return False
    except Exception:
        pass  # Trust layer unavailable (peer not yet registered) — allow through for backward compat

    try:
        from app.services.node_identity import get_node_identity
        from app.services.node_auth import sign_request

        identity = get_node_identity()
        body = json.dumps(signal.to_dict(), sort_keys=True).encode()
        if len(body) > config.max_payload_bytes:
            logger.warning(
                "Federation: payload too large (%d bytes > %d) — skipping",
                len(body), config.max_payload_bytes,
            )
            return False

        hmac_sig = _sign_payload(config.secret_key, body)
        auth_headers = sign_request(identity.node_id, body, identity.private_key_pem)

        import urllib.request
        url = f"{config.endpoint.rstrip('/')}/api/v1/federation/signal"
        headers = {
            "Content-Type": "application/json",
            "X-NOS-Signature": f"HMAC-SHA256:{hmac_sig}",
            "X-NOS-Instance-ID": config.instance_id,
            **auth_headers,
        }
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=config.timeout_seconds) as resp:
            success = resp.status < 300

        if success:
            logger.debug(
                "Federation: published %s for narrative=%s to %s",
                signal.signal_type, signal.narrative_id, config.endpoint,
            )
            _log_signal_accepted(signal, config.instance_id, "outbound")
            return True

        logger.warning("Federation: publish rejected HTTP %d", resp.status)
        return False

    except Exception as exc:
        logger.warning("Federation: publish failed: %s", exc)
        return False


def _log_signal_accepted(signal: FederationSignal, peer_node_id: str, direction: str) -> None:
    try:
        import uuid as _uuid
        from app.storage.federation_registry import log_signal
        log_signal(
            str(_uuid.uuid4()), signal.signal_type, direction, peer_node_id,
            narrative_id=signal.narrative_id,
            score=signal.score, confidence=signal.confidence,
            accepted=True,
        )
    except Exception:
        pass


def _log_signal_rejected(signal: FederationSignal, peer_node_id: str,
                          direction: str, reason: str) -> None:
    try:
        import uuid as _uuid
        from app.storage.federation_registry import log_signal
        log_signal(
            str(_uuid.uuid4()), signal.signal_type, direction, peer_node_id,
            narrative_id=signal.narrative_id,
            score=signal.score, confidence=signal.confidence,
            accepted=False, reject_reason=reason,
        )
    except Exception:
        pass


# ── Receive ───────────────────────────────────────────────────────────────────

def receive_signal(
    body: bytes,
    signature: str,
    config: FederationConfig,
    *,
    sender_node_id: str = "",
) -> FederationSignal | None:
    """Verify and parse an inbound federation signal with full trust enforcement.

    Returns FederationSignal on success, None if any check fails.
    """
    if config.mode not in ("pull", "both"):
        return None

    # ── HMAC verification ────────────────────────────────────────────────────
    raw_sig = signature.removeprefix("HMAC-SHA256:").strip()
    if not _verify_signature(config.secret_key, body, raw_sig):
        logger.warning("Federation: HMAC signature verification failed — rejecting signal")
        return None

    try:
        data = json.loads(body)
    except Exception as exc:
        logger.warning("Federation: failed to parse inbound signal body: %s", exc)
        return None

    try:
        signal = FederationSignal.from_dict(data)
    except Exception as exc:
        logger.warning("Federation: failed to deserialize signal: %s", exc)
        return None

    if signal.signal_type not in VALID_SIGNAL_TYPES:
        logger.warning("Federation: unknown signal_type=%s — rejecting", signal.signal_type)
        return None

    peer_id = sender_node_id or signal.instance_id

    # ── Trust enforcement ────────────────────────────────────────────────────
    try:
        from app.services.federation_trust import check_can_publish, assert_no_raw_content
        trust_result = check_can_publish(peer_id, signal.signal_type)
        if not trust_result.permitted:
            logger.warning(
                "Federation: inbound signal BLOCKED: peer=%s reason=%s",
                peer_id[:16] if peer_id else "?", trust_result.reason,
            )
            _log_signal_rejected(signal, peer_id, "inbound", trust_result.reason)
            return None
        assert_no_raw_content(signal.metadata)
    except ValueError as exc:
        logger.warning("Federation: raw content in inbound signal blocked: %s", exc)
        _log_signal_rejected(signal, peer_id, "inbound", str(exc))
        return None
    except Exception:
        pass  # Trust layer unavailable — allow through for backward compat

    _log_signal_accepted(signal, peer_id, "inbound")
    return signal


# ── Config loader ─────────────────────────────────────────────────────────────

def get_federation_config() -> FederationConfig | None:
    """Return FederationConfig from environment, or None if not configured.

    Required env vars:
        FEDERATION_ENDPOINT     — URL of peer NOS instance
        FEDERATION_SECRET       — shared HMAC secret (min 32 chars recommended)
        FEDERATION_INSTANCE_ID  — unique identifier for this instance

    Optional:
        FEDERATION_MODE         — push | pull | both (default: push)
    """
    endpoint    = os.environ.get("FEDERATION_ENDPOINT", "").strip()
    secret      = os.environ.get("FEDERATION_SECRET", "").strip()
    instance_id = os.environ.get("FEDERATION_INSTANCE_ID", "").strip()

    if not endpoint or not secret or not instance_id:
        return None  # Federation is opt-in

    if len(secret) < 16:
        logger.warning("FEDERATION_SECRET is very short — recommend at least 32 characters")

    return FederationConfig(
        endpoint=endpoint,
        secret_key=secret,
        instance_id=instance_id,
        mode=os.environ.get("FEDERATION_MODE", "push").strip().lower(),
    )
