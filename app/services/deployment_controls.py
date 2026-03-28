from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict

from app.storage.audit_repository import record_audit_event
from app.storage.db_provider import connect, return_connection
from app.services.tenant_context import get_tenant_id


def suspend_deployment(deployment_id: int, analyst_id: str, reason: str = "") -> Dict[str, Any]:
    return _update_deployment_control(
        deployment_id=deployment_id,
        analyst_id=analyst_id,
        reason=reason,
        next_status="suspended",
        action="suspend_deployment",
    )


def rollback_deployment(deployment_id: int, analyst_id: str, reason: str = "") -> Dict[str, Any]:
    return _update_deployment_control(
        deployment_id=deployment_id,
        analyst_id=analyst_id,
        reason=reason,
        next_status="rollback_requested",
        action="rollback_deployment",
    )


def _update_deployment_control(
    *,
    deployment_id: int,
    analyst_id: str,
    reason: str,
    next_status: str,
    action: str,
) -> Dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT id, channel, deployment_status, delivery_proof_json
            FROM response_deployments
            WHERE id = ? AND tenant_id = ?
            LIMIT 1
            """,
            (deployment_id, get_tenant_id()),
        ).fetchone()
        if not row:
            return {"deployment_id": deployment_id, "updated": False, "reason": "not_found"}

        existing = dict(row)
        proof = _load_json(existing.get("delivery_proof_json"))
        proof["control_action"] = action
        proof["control_actor"] = analyst_id
        proof["control_reason"] = reason
        proof["control_at"] = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            UPDATE response_deployments
            SET deployment_status = ?, delivery_proof_json = ?
            WHERE id = ? AND tenant_id = ?
            """,
            (next_status, json.dumps(proof), deployment_id, get_tenant_id()),
        )
        conn.commit()
        try:
            record_audit_event(
                actor_type="human",
                actor_id=analyst_id,
                role="analyst",
                action=action,
                status="success",
                resource=f"deployment:{deployment_id}",
                detail=f"channel={existing.get('channel')} from={existing.get('deployment_status')} to={next_status}",
            )
        except Exception:
            pass
        return {
            "deployment_id": deployment_id,
            "updated": True,
            "deployment_status": next_status,
            "channel": existing.get("channel"),
        }
    finally:
        return_connection(conn)


def _load_json(value: Any) -> Dict[str, Any]:
    try:
        return json.loads(value or "{}")
    except Exception:
        return {}
