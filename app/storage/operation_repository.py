"""Operation Repository — upgrade/rollback execution lifecycle management.

State machine for upgrade_operations (CA Section 3.2 mandate):

    pending  →  running  →  success
                         ↘  failed

Transitions:
  pending  → running   : node acknowledges it has started execution
  running  → success   : node reports successful upgrade + version verified
  running  → failed    : node reports failure with error detail
  *        → cancelled : hub cancels a pending/running operation

Nodes poll GET /api/v1/control/operations/pending?node_id=X to receive work.
Nodes report progress via POST /api/v1/control/operations/{op_id}/status.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query

logger = get_logger("operation_repository")

# Execution states
STATE_PENDING   = "pending"
STATE_RUNNING   = "running"
STATE_SUCCESS   = "success"
STATE_FAILED    = "failed"
STATE_CANCELLED = "cancelled"

_VALID_TRANSITIONS: dict[str, set[str]] = {
    STATE_PENDING:   {STATE_RUNNING, STATE_CANCELLED},
    STATE_RUNNING:   {STATE_SUCCESS, STATE_FAILED, STATE_CANCELLED},
    STATE_SUCCESS:   set(),
    STATE_FAILED:    set(),
    STATE_CANCELLED: set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── State transitions ──────────────────────────────────────────────────────────

def transition_operation(
    operation_id: str,
    new_state: str,
    *,
    error_detail: str | None = None,
    verified_version: str | None = None,
) -> None:
    """Advance an operation to a new state, enforcing valid transitions.

    Raises ValueError on invalid transition or unknown operation_id.
    """
    conn = get_connection()
    row = execute(
        conn,
        "SELECT status FROM upgrade_operations WHERE operation_id=?",
        (operation_id,),
    ).fetchone()

    if not row:
        raise ValueError(f"Operation not found: {operation_id}")

    current = row[0] if isinstance(row, (list, tuple)) else row["status"]
    allowed = _VALID_TRANSITIONS.get(current, set())
    if new_state not in allowed:
        raise ValueError(
            f"Invalid transition: {current!r} → {new_state!r} "
            f"(allowed: {sorted(allowed)})"
        )

    now = _now()
    updates: list[str] = ["status=?"]
    params: list[Any]  = [new_state]

    if new_state == STATE_RUNNING:
        updates.append("running_at=?");    params.append(now)
        updates.append("started_at=?");    params.append(now)
    elif new_state in (STATE_SUCCESS, STATE_FAILED, STATE_CANCELLED):
        updates.append("completed_at=?");  params.append(now)

    if error_detail is not None:
        updates.append("error_detail=?");  params.append(error_detail)
    if verified_version is not None:
        updates.append("verified_version=?"); params.append(verified_version)

    params.append(operation_id)
    execute(
        conn,
        f"UPDATE upgrade_operations SET {', '.join(updates)} WHERE operation_id=?",
        tuple(params),
    )
    conn.commit()
    logger.info("Operation %s: %s → %s", operation_id[:8], current, new_state)


def acknowledge_operation(
    operation_id: str,
    node_id: str,
    *,
    verified_version: str | None = None,
) -> None:
    """Mark that a node has acknowledged receipt of the operation.

    Called when the node receives and begins execution (pending → running).
    """
    conn = get_connection()
    now = _now()
    execute(
        conn,
        "UPDATE upgrade_operations "
        "SET node_acknowledged_at=?, status=?, running_at=?, started_at=? "
        "WHERE operation_id=? AND node_id=? AND status=?",
        (now, STATE_RUNNING, now, now, operation_id, node_id, STATE_PENDING),
    )
    if verified_version:
        execute(
            conn,
            "UPDATE upgrade_operations SET verified_version=? WHERE operation_id=?",
            (verified_version, operation_id),
        )
    conn.commit()
    logger.info("Operation %s acknowledged by node=%s", operation_id[:8], node_id[:16])


def complete_operation(
    operation_id: str,
    *,
    success: bool,
    error_detail: str | None = None,
    verified_version: str | None = None,
) -> None:
    """Record final outcome of an operation (success or failure)."""
    new_state = STATE_SUCCESS if success else STATE_FAILED
    transition_operation(
        operation_id,
        new_state,
        error_detail=error_detail,
        verified_version=verified_version,
    )

    # Update the node's nos_version in the registry on success
    if success and verified_version:
        try:
            conn = get_connection()
            row = execute(
                conn,
                "SELECT node_id FROM upgrade_operations WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            if row:
                node_id = row[0] if isinstance(row, (list, tuple)) else row["node_id"]
                from app.storage.deployment_registry import register_node, STATUS_ACTIVE, update_node_status
                update_node_status(node_id, STATUS_ACTIVE)
                execute(
                    conn,
                    "UPDATE deployment_registry SET nos_version=?, status=? WHERE node_id=?",
                    (verified_version, STATUS_ACTIVE, node_id),
                )
                conn.commit()
                logger.info(
                    "Node %s upgraded to version %s", node_id[:16], verified_version
                )
        except Exception as exc:
            logger.warning("Failed to update node version after success: %s", exc)


def cancel_operation(operation_id: str) -> None:
    """Cancel a pending or running operation from the hub."""
    transition_operation(operation_id, STATE_CANCELLED)


# ── Polling (node-side) ────────────────────────────────────────────────────────

def get_pending_operations(node_id: str) -> list[dict[str, Any]]:
    """Return pending operations for a specific node (node polling endpoint)."""
    conn = get_connection()
    frame = read_sql_query(
        "SELECT operation_id, operation_type, from_version, to_version, "
        "initiated_by, status, rollback_of, created_at "
        "FROM upgrade_operations "
        "WHERE node_id=? AND status=? "
        "ORDER BY created_at ASC",
        conn,
        params=(node_id, STATE_PENDING),
    )
    return frame.to_dict("records")


def get_operation(operation_id: str) -> dict[str, Any] | None:
    """Return a single operation record by ID."""
    conn = get_connection()
    row = execute(
        conn,
        "SELECT operation_id, node_id, operation_type, from_version, to_version, "
        "initiated_by, status, started_at, running_at, completed_at, "
        "error_detail, verified_version, node_acknowledged_at, rollback_of, created_at "
        "FROM upgrade_operations WHERE operation_id=?",
        (operation_id,),
    ).fetchone()
    if not row:
        return None
    cols = [
        "operation_id", "node_id", "operation_type", "from_version", "to_version",
        "initiated_by", "status", "started_at", "running_at", "completed_at",
        "error_detail", "verified_version", "node_acknowledged_at", "rollback_of", "created_at",
    ]
    return dict(zip(cols, row)) if isinstance(row, (list, tuple)) else dict(row)
