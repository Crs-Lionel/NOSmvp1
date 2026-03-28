"""Federation Registry — trusted peer management.

Every node this instance exchanges signals with must be registered here first.
Trust tier is authoritative: TIER_COMPROMISED (-1) and TIER_UNTRUSTED (3)
peers are blocked at the trust enforcement layer before any signal exchange.

Peer lifecycle:
  pending  → active     : handshake completed, cert verified
  active   → degraded   : missed heartbeats or signature failures
  active   → blocked    : tier set to TIER_COMPROMISED
  *        → removed    : explicit removal (no hard delete — status only)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar

logger = get_logger("federation_registry")

# Peer status values
PEER_STATUS_PENDING  = "pending"
PEER_STATUS_ACTIVE   = "active"
PEER_STATUS_DEGRADED = "degraded"
PEER_STATUS_BLOCKED  = "blocked"
PEER_STATUS_REMOVED  = "removed"

# Trust tiers (mirrors deployment_registry constants)
TIER_AUTHORITY   =  0
TIER_TRUSTED     =  1
TIER_OBSERVER    =  2
TIER_UNTRUSTED   =  3
TIER_COMPROMISED = -1

# Tiers eligible for federation participation
FEDERATION_ELIGIBLE_TIERS = {TIER_AUTHORITY, TIER_TRUSTED, TIER_OBSERVER}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Peer registration ──────────────────────────────────────────────────────────

def register_peer(
    node_id: str,
    federation_endpoint: str,
    *,
    node_name: str | None = None,
    cert_pem: str | None = None,
    trust_tier: int = TIER_TRUSTED,
    allowed_signal_types: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Register or update a federation peer."""
    conn = get_connection()
    now = _now()
    tenant_id = get_tenant_id()
    sig_types = ",".join(allowed_signal_types) if allowed_signal_types else \
        "NTI_SCORE,ACTOR_RISK,NARRATIVE_FINGERPRINT"

    execute(
        conn,
        """
        INSERT INTO federation_peers
        (node_id, node_name, federation_endpoint, cert_pem, trust_tier, status,
         allowed_signal_types, registered_at, tenant_id, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(node_id) DO UPDATE SET
            node_name=excluded.node_name,
            federation_endpoint=excluded.federation_endpoint,
            cert_pem=COALESCE(excluded.cert_pem, cert_pem),
            trust_tier=excluded.trust_tier,
            allowed_signal_types=excluded.allowed_signal_types,
            metadata=excluded.metadata
        """,
        (
            node_id, node_name, federation_endpoint, cert_pem,
            trust_tier, PEER_STATUS_PENDING, sig_types,
            now, tenant_id,
            json.dumps(metadata) if metadata else None,
        ),
    )
    conn.commit()
    logger.info(
        "Federation peer registered: node=%s endpoint=%s tier=%d",
        node_id[:16], federation_endpoint, trust_tier,
    )


def activate_peer(node_id: str) -> None:
    """Mark a peer as active after successful handshake."""
    conn = get_connection()
    now = _now()
    execute(
        conn,
        "UPDATE federation_peers SET status=?, last_handshake_at=?, handshake_count=handshake_count+1 "
        "WHERE node_id=?",
        (PEER_STATUS_ACTIVE, now, node_id),
    )
    conn.commit()
    logger.info("Federation peer activated: node=%s", node_id[:16])


def update_peer_cert(node_id: str, cert_pem: str) -> None:
    """Store or refresh the peer's certificate."""
    conn = get_connection()
    execute(
        conn,
        "UPDATE federation_peers SET cert_pem=? WHERE node_id=?",
        (cert_pem, node_id),
    )
    conn.commit()


def set_peer_trust(node_id: str, tier: int) -> None:
    """Set trust tier for a peer. TIER_COMPROMISED sets status=blocked."""
    conn = get_connection()
    status = PEER_STATUS_BLOCKED if tier == TIER_COMPROMISED else PEER_STATUS_ACTIVE
    execute(
        conn,
        "UPDATE federation_peers SET trust_tier=?, status=? WHERE node_id=?",
        (tier, status, node_id),
    )
    conn.commit()
    if tier == TIER_COMPROMISED:
        logger.warning("FEDERATION PEER BLOCKED (compromised): node=%s", node_id[:16])
    else:
        logger.info("Federation peer trust tier set: node=%s tier=%d", node_id[:16], tier)


def record_signal_activity(node_id: str) -> None:
    """Update last_signal_at timestamp for a peer."""
    conn = get_connection()
    execute(
        conn,
        "UPDATE federation_peers SET last_signal_at=? WHERE node_id=?",
        (_now(), node_id),
    )
    conn.commit()


# ── Peer queries ───────────────────────────────────────────────────────────────

def get_peer(node_id: str) -> dict[str, Any] | None:
    """Return a peer record by node_id."""
    conn = get_connection()
    row = execute(
        conn,
        "SELECT node_id, node_name, federation_endpoint, cert_pem, trust_tier, status, "
        "allowed_signal_types, handshake_count, last_handshake_at, last_signal_at, registered_at "
        "FROM federation_peers WHERE node_id=? AND tenant_id=?",
        (node_id, get_tenant_id()),
    ).fetchone()
    if not row:
        return None
    cols = [
        "node_id", "node_name", "federation_endpoint", "cert_pem", "trust_tier", "status",
        "allowed_signal_types", "handshake_count", "last_handshake_at",
        "last_signal_at", "registered_at",
    ]
    return dict(zip(cols, row)) if isinstance(row, (list, tuple)) else dict(row)


def list_peers(
    status: str | None = None,
    trust_tier: int | None = None,
    include_blocked: bool = False,
) -> list[dict[str, Any]]:
    """List federation peers. Excludes compromised/blocked by default."""
    filters = ["tenant_id=?"]
    params: list[Any] = [get_tenant_id()]

    if not include_blocked:
        filters.append("trust_tier != -1")
        filters.append("status != 'blocked'")
    if status:
        filters.append("status=?"); params.append(status)
    if trust_tier is not None:
        filters.append("trust_tier=?"); params.append(trust_tier)

    where = "WHERE " + " AND ".join(filters)
    conn = get_connection()
    frame = read_sql_query(
        f"SELECT node_id, node_name, federation_endpoint, trust_tier, status, "
        f"allowed_signal_types, handshake_count, last_handshake_at, last_signal_at "
        f"FROM federation_peers {where} ORDER BY trust_tier ASC, last_handshake_at DESC",
        conn, params=tuple(params),
    )
    return frame.to_dict("records")


# ── Signal audit log ───────────────────────────────────────────────────────────

def log_signal(
    signal_id: str,
    signal_type: str,
    direction: str,
    peer_node_id: str,
    *,
    narrative_id: str | None = None,
    score: float | None = None,
    confidence: float | None = None,
    resolution: str | None = None,
    trust_tier: int | None = None,
    accepted: bool = True,
    reject_reason: str | None = None,
) -> None:
    """Append a signal exchange record to the immutable audit log.
    Raw content is NEVER logged here.
    """
    try:
        conn = get_connection()
        execute(
            conn,
            """
            INSERT INTO federation_signals_log
            (signal_id, signal_type, direction, peer_node_id, narrative_id,
             score, confidence, resolution, trust_tier, accepted, reject_reason,
             tenant_id, logged_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                signal_id, signal_type, direction, peer_node_id,
                narrative_id, score, confidence, resolution, trust_tier,
                1 if accepted else 0, reject_reason,
                get_tenant_id(), _now(),
            ),
        )
        conn.commit()
        if accepted:
            record_signal_activity(peer_node_id)
    except Exception as exc:
        logger.warning("Failed to log federation signal: %s", exc)


def get_signal_log(
    peer_node_id: str | None = None,
    signal_type: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Query the federation signal audit log."""
    filters = ["tenant_id=?"]
    params: list[Any] = [get_tenant_id()]
    if peer_node_id:
        filters.append("peer_node_id=?"); params.append(peer_node_id)
    if signal_type:
        filters.append("signal_type=?"); params.append(signal_type)
    where = "WHERE " + " AND ".join(filters)
    conn = get_connection()
    frame = read_sql_query(
        f"SELECT signal_id, signal_type, direction, peer_node_id, narrative_id, "
        f"score, confidence, resolution, trust_tier, accepted, reject_reason, logged_at "
        f"FROM federation_signals_log {where} ORDER BY logged_at DESC LIMIT {int(limit)}",
        conn, params=tuple(params),
    )
    return frame.to_dict("records")
