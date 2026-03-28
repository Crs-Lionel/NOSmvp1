"""Deployment Registry — tracks all known NOS nodes across the fleet.

Every node (this instance + known peers) has exactly one row.
Telemetry snapshots are written on each heartbeat.
Upgrade operations are logged to upgrade_operations for full auditability.

Self-registration: called on startup via control_plane_client.py
Peer registration: called when a node phones home to this hub
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar

logger = get_logger("deployment_registry")

# Node status values
STATUS_ACTIVE    = "active"
STATUS_DEGRADED  = "degraded"
STATUS_OFFLINE   = "offline"
STATUS_UNKNOWN   = "unknown"
STATUS_UPGRADING = "upgrading"

# Trust tiers (Decision 2.4.2)
TIER_AUTHORITY   = 0
TIER_TRUSTED     = 1
TIER_OBSERVER    = 2
TIER_UNTRUSTED   = 3
TIER_COMPROMISED = -1


def register_node(
    *,
    node_id: str,
    node_name: str | None = None,
    environment: str = "cloud",
    nos_version: str | None = None,
    schema_version: int | None = None,
    hub_url: str | None = None,
    hub_node_id: str | None = None,
    cert_fingerprint: str | None = None,
    trust_tier: int = TIER_TRUSTED,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Register or update a node in the deployment registry."""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    execute(
        conn,
        """
        INSERT INTO deployment_registry
        (node_id, node_name, environment, nos_version, schema_version, hub_url,
         hub_node_id, status, trust_tier, registered_at, last_seen,
         cert_fingerprint, tenant_id, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(node_id) DO UPDATE SET
            node_name=excluded.node_name,
            environment=excluded.environment,
            nos_version=excluded.nos_version,
            schema_version=excluded.schema_version,
            hub_url=excluded.hub_url,
            hub_node_id=excluded.hub_node_id,
            last_seen=excluded.last_seen,
            cert_fingerprint=excluded.cert_fingerprint,
            metadata=excluded.metadata
        """,
        (
            node_id,
            node_name,
            environment,
            nos_version,
            schema_version,
            hub_url,
            hub_node_id,
            STATUS_ACTIVE,
            trust_tier,
            now,
            now,
            cert_fingerprint,
            get_tenant_id(),
            json.dumps(metadata) if metadata else None,
        ),
    )
    conn.commit()
    logger.info("Node registered: %s (env=%s, version=%s)", node_id[:16], environment, nos_version)


def update_node_status(node_id: str, status: str, last_seen: str | None = None) -> None:
    conn = get_connection()
    execute(
        conn,
        "UPDATE deployment_registry SET status=?, last_seen=? WHERE node_id=?",
        (status, last_seen or datetime.now(timezone.utc).isoformat(), node_id),
    )
    conn.commit()


def set_trust_tier(node_id: str, tier: int) -> None:
    """Set the trust tier for a node. Compromised nodes (tier -1) are blocked."""
    conn = get_connection()
    execute(
        conn,
        "UPDATE deployment_registry SET trust_tier=? WHERE node_id=?",
        (tier, node_id),
    )
    conn.commit()
    if tier == TIER_COMPROMISED:
        logger.warning("NODE COMPROMISED AND ISOLATED: %s", node_id[:16])
    else:
        logger.info("Trust tier set: node=%s tier=%d", node_id[:16], tier)


def get_node(node_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    row = execute(
        conn,
        "SELECT * FROM deployment_registry WHERE node_id=?",
        (node_id,),
    ).fetchone()
    if not row:
        return None
    return dict(zip([d[0] for d in execute(conn, "PRAGMA table_info(deployment_registry)").fetchall()], row)) \
        if isinstance(row, (list, tuple)) else dict(row)


def list_nodes(status: str | None = None, trust_tier: int | None = None) -> list[dict[str, Any]]:
    filters, params = [], []
    if status:
        filters.append("status=?"); params.append(status)
    if trust_tier is not None:
        filters.append("trust_tier=?"); params.append(trust_tier)
    # Exclude compromised nodes from normal listings
    filters.append("trust_tier != -1")
    where = "WHERE " + " AND ".join(filters) if filters else ""
    conn = get_connection()
    frame = read_sql_query(
        f"SELECT node_id, node_name, environment, nos_version, schema_version, "
        f"status, trust_tier, last_seen, registered_at FROM deployment_registry {where} "
        f"ORDER BY last_seen DESC",
        conn,
        params=tuple(params),
    )
    return frame.to_dict("records")


# ── Telemetry ─────────────────────────────────────────────────────────────────

def record_telemetry(
    node_id: str,
    *,
    nos_version: str | None = None,
    schema_version: int | None = None,
    status: str = STATUS_ACTIVE,
    active_workers: int | None = None,
    queue_depth: int | None = None,
    cpu_pct: float | None = None,
    mem_mb: float | None = None,
    uptime_seconds: int | None = None,
    error_count: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Write a telemetry snapshot from a node heartbeat."""
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO telemetry_snapshots
        (node_id, snapshot_type, nos_version, schema_version, status,
         active_workers, queue_depth, cpu_pct, mem_mb,
         uptime_seconds, error_count, metadata, recorded_at)
        VALUES (?, 'heartbeat', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            node_id, nos_version, schema_version, status,
            active_workers, queue_depth, cpu_pct, mem_mb,
            uptime_seconds, error_count,
            json.dumps(metadata) if metadata else None,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    # Update last_seen + status on the registry row
    update_node_status(node_id, status)
    conn.commit()


def get_fleet_health() -> dict[str, Any]:
    """Return aggregated fleet health snapshot."""
    conn = get_connection()
    rows = execute(
        conn,
        """
        SELECT status, COUNT(*) as cnt
        FROM deployment_registry
        WHERE trust_tier != -1
        GROUP BY status
        """,
    ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        s, c = (row[0], row[1]) if isinstance(row, (list, tuple)) else (row["status"], row["cnt"])
        counts[s] = c
    total = sum(counts.values())
    return {
        "total_nodes": total,
        "by_status":   counts,
        "healthy":     counts.get(STATUS_ACTIVE, 0),
        "degraded":    counts.get(STATUS_DEGRADED, 0),
        "offline":     counts.get(STATUS_OFFLINE, 0),
    }


# ── Upgrade operations ────────────────────────────────────────────────────────

def create_upgrade_operation(
    node_id: str,
    *,
    operation_type: str = "upgrade",
    from_version: str | None = None,
    to_version: str | None = None,
    initiated_by: str = "control_plane",
    rollback_of: str | None = None,
) -> str:
    """Create an upgrade operation record. Returns operation_id."""
    operation_id = str(uuid.uuid4())
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO upgrade_operations
        (operation_id, node_id, operation_type, from_version, to_version,
         initiated_by, status, rollback_of, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (
            operation_id, node_id, operation_type,
            from_version, to_version, initiated_by,
            rollback_of, datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    logger.info(
        "Upgrade operation created: %s node=%s %s->%s",
        operation_id[:8], node_id[:16], from_version, to_version,
    )
    return operation_id


def complete_upgrade_operation(
    operation_id: str,
    *,
    success: bool,
    error_detail: str | None = None,
) -> None:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    status = "completed" if success else "failed"
    execute(
        conn,
        """
        UPDATE upgrade_operations
        SET status=?, completed_at=?, error_detail=?
        WHERE operation_id=?
        """,
        (status, now, error_detail, operation_id),
    )
    conn.commit()


def list_upgrade_history(node_id: str, limit: int = 20) -> list[dict[str, Any]]:
    conn = get_connection()
    frame = read_sql_query(
        "SELECT operation_id, operation_type, from_version, to_version, "
        "initiated_by, status, started_at, completed_at, error_detail, created_at "
        "FROM upgrade_operations WHERE node_id=? ORDER BY created_at DESC LIMIT ?",
        conn,
        params=(node_id, limit),
    )
    return frame.to_dict("records")
