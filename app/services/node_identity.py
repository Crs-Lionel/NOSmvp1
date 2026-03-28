"""Node Identity Service — cryptographic identity for every NOS deployment.

Each deployment generates a unique X.509 self-signed certificate on first boot.
The certificate fingerprint (SHA-256 of the DER-encoded public key) serves as
the canonical node_id across all control plane interactions.

Design principles:
- Works in all environments including air-gap (no PKI dependency)
- Identity is persisted in the database so it survives restarts
- Certs are auto-rotated before expiry
- Hub verifies node identity via cert fingerprint during registration
- All control plane and federation interactions must present a valid node cert

Usage:
    from app.services.node_identity import get_node_identity, NodeIdentity

    identity = get_node_identity()
    # identity.node_id    — stable SHA-256 fingerprint
    # identity.cert_pem   — PEM-encoded X.509 cert
    # identity.sign(data) — sign bytes with the node's private key
    # identity.verify_signature(data, sig, peer_cert_pem) — verify peer
"""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Any

from app.services.logger import get_logger

logger = get_logger("node_identity")

_CERT_VALIDITY_DAYS = 365
_CERT_RENEWAL_DAYS  = 30   # renew when fewer than this many days remain

_identity_lock = threading.Lock()
_cached_identity: NodeIdentity | None = None


@dataclass
class NodeIdentity:
    node_id:     str          # SHA-256 hex fingerprint of public key
    cert_pem:    str          # PEM-encoded self-signed X.509 certificate
    private_key_pem: str      # PEM-encoded private key (RSA-2048)
    issued_at:   str          # ISO timestamp
    expires_at:  str          # ISO timestamp
    environment: str          # cloud | vpc | onprem | airgap | edge

    def sign(self, data: bytes) -> bytes:
        """Sign data with this node's private key (PKCS1v15 + SHA-256)."""
        try:
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import padding
            key = serialization.load_pem_private_key(
                self.private_key_pem.encode(), password=None
            )
            return key.sign(data, padding.PKCS1v15(), hashes.SHA256())
        except Exception as exc:
            raise RuntimeError(f"Node signing failed: {exc}") from exc

    def verify_signature(self, data: bytes, signature: bytes, peer_cert_pem: str) -> bool:
        """Verify a signature made by a peer node against its cert."""
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding
            cert = x509.load_pem_x509_certificate(peer_cert_pem.encode())
            pub_key = cert.public_key()
            pub_key.verify(signature, data, padding.PKCS1v15(), hashes.SHA256())
            return True
        except Exception:
            return False

    def is_expiring_soon(self) -> bool:
        """True if cert expires within CERT_RENEWAL_DAYS."""
        try:
            exp = datetime.fromisoformat(self.expires_at)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            threshold = datetime.now(timezone.utc) + timedelta(days=_CERT_RENEWAL_DAYS)
            return exp < threshold
        except Exception:
            return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id":     self.node_id,
            "cert_pem":    self.cert_pem,
            "issued_at":   self.issued_at,
            "expires_at":  self.expires_at,
            "environment": self.environment,
        }


# ── Certificate generation ────────────────────────────────────────────────────

def _generate_certificate(environment: str) -> NodeIdentity:
    """Generate a new self-signed X.509 certificate for this node."""
    try:
        from cryptography import x509
        from cryptography.x509.oid import NameOID
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        import os

        # Generate RSA-2048 key
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )

        # Derive node_id from public key fingerprint
        pub_der = private_key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        node_id = hashlib.sha256(pub_der).hexdigest()

        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=_CERT_VALIDITY_DAYS)

        subject = issuer = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME,         f"nos-node-{node_id[:16]}"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME,   "Narrative OS"),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT, f"env:{environment}"),
        ])

        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(private_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(expires)
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None), critical=True
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(private_key.public_key()),
                critical=False,
            )
            .sign(private_key, hashes.SHA256())
        )

        cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
        key_pem  = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ).decode()

        return NodeIdentity(
            node_id=node_id,
            cert_pem=cert_pem,
            private_key_pem=key_pem,
            issued_at=now.isoformat(),
            expires_at=expires.isoformat(),
            environment=environment,
        )

    except ImportError:
        # cryptography package not available — generate a deterministic stub identity
        logger.warning(
            "cryptography package not installed — using stub node identity. "
            "Install with: pip install cryptography"
        )
        return _generate_stub_identity(environment)


def _generate_stub_identity(environment: str) -> NodeIdentity:
    """Fallback identity when cryptography package is absent.

    Uses a UUID-based node_id derived from hostname + environment.
    No signing capability — control plane interactions will be unsigned.
    """
    import socket
    seed = f"nos:{socket.gethostname()}:{environment}"
    node_id = hashlib.sha256(seed.encode()).hexdigest()
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=_CERT_VALIDITY_DAYS)
    return NodeIdentity(
        node_id=node_id,
        cert_pem="",
        private_key_pem="",
        issued_at=now.isoformat(),
        expires_at=expires.isoformat(),
        environment=environment,
    )


# ── Persistence ───────────────────────────────────────────────────────────────

def _save_identity(identity: NodeIdentity) -> None:
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()
        execute(
            conn,
            """
            INSERT OR REPLACE INTO node_certificates
            (node_id, cert_pem, private_key_pem, issued_at, expires_at, environment, active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (
                identity.node_id,
                identity.cert_pem,
                identity.private_key_pem,
                identity.issued_at,
                identity.expires_at,
                identity.environment,
            ),
        )
        # Mark all other certs as inactive
        execute(
            conn,
            "UPDATE node_certificates SET active=0 WHERE node_id != ?",
            (identity.node_id,),
        )
        conn.commit()
    except Exception as exc:
        logger.warning("Failed to persist node identity: %s", exc)


def _load_identity() -> NodeIdentity | None:
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()
        row = execute(
            conn,
            "SELECT node_id, cert_pem, private_key_pem, issued_at, expires_at, environment "
            "FROM node_certificates WHERE active=1 ORDER BY issued_at DESC LIMIT 1",
        ).fetchone()
        if not row:
            return None
        if isinstance(row, dict):
            return NodeIdentity(**{k: row[k] for k in row.keys()})
        return NodeIdentity(
            node_id=row[0], cert_pem=row[1], private_key_pem=row[2],
            issued_at=row[3], expires_at=row[4], environment=row[5],
        )
    except Exception as exc:
        logger.debug("Could not load node identity from DB: %s", exc)
        return None


# ── Public API ────────────────────────────────────────────────────────────────

def get_node_identity(force_new: bool = False) -> NodeIdentity:
    """Return the active node identity, generating one if needed.

    Thread-safe. Cached after first call.
    Auto-rotates if the cert is expiring within CERT_RENEWAL_DAYS.
    """
    global _cached_identity

    if _cached_identity is not None and not force_new:
        if not _cached_identity.is_expiring_soon():
            return _cached_identity

    with _identity_lock:
        if _cached_identity is not None and not force_new:
            if not _cached_identity.is_expiring_soon():
                return _cached_identity

        import os
        environment = os.environ.get("APP_ENV", "cloud")

        # Try loading from DB
        if not force_new:
            existing = _load_identity()
            if existing and not existing.is_expiring_soon():
                _cached_identity = existing
                logger.debug("Loaded node identity from DB: %s", existing.node_id[:16])
                return _cached_identity

        # Generate new
        identity = _generate_certificate(environment)
        _save_identity(identity)
        _cached_identity = identity
        logger.info(
            "Node identity %s (env=%s, expires=%s)",
            identity.node_id[:16], identity.environment,
            identity.expires_at[:10],
        )
        return identity


def rotate_node_identity() -> NodeIdentity:
    """Force-rotate the node identity. Logs the rotation as an audit event."""
    global _cached_identity
    old_id = _cached_identity.node_id[:16] if _cached_identity else "none"
    new_identity = get_node_identity(force_new=True)
    logger.warning(
        "Node identity rotated: %s -> %s",
        old_id, new_identity.node_id[:16],
    )
    try:
        from app.storage.audit_repository import record_audit_event
        record_audit_event(
            actor_type="system",
            actor_id="node_identity",
            role="system",
            action="rotate_cert",
            status="success",
            resource="node_identity",
            detail=f"old={old_id} new={new_identity.node_id[:16]}",
        )
    except Exception:
        pass
    return new_identity
