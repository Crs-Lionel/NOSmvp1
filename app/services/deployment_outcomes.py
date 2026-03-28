from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.lineage_repository import record_lineage
from app.storage.audit_repository import record_audit_event
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres


logger = get_logger("deployment_outcomes")


def ingest_channel_outcome(
    deployment_id: int,
    *,
    reach_estimate: int | None = None,
    outcome_status: str | None = None,
    proof: Dict[str, Any] | None = None,
    analyst_id: str = "system",
) -> Dict[str, Any]:
    conn = connect()
    proof = proof or {}
    ph = "%s" if is_postgres() else "?"
    try:
        row = execute(
            conn,
            f"""
            SELECT id, deployment_status, delivery_proof_json, reach_estimate
            FROM response_deployments
            WHERE id = {ph} AND tenant_id = {ph}
            LIMIT 1
            """,
            (deployment_id, get_tenant_id()),
        ).fetchone()
        if row is None:
            raise ValueError(f"Deployment {deployment_id} not found")

        current = dict(row)
        try:
            existing_proof = json.loads(current.get("delivery_proof_json") or "{}")
        except Exception:
            existing_proof = {}

        merged_proof = {
            **existing_proof,
            **proof,
            "outcome_ingested_at": datetime.now(timezone.utc).isoformat(),
        }
        normalized_metrics = _normalize_metrics(merged_proof)
        if normalized_metrics:
            merged_proof["normalized_metrics"] = normalized_metrics
        merged_proof["lineage"] = {
            "deployment_id": deployment_id,
            "observed_by": analyst_id,
            "status": outcome_status or current.get("deployment_status"),
        }
        next_status = outcome_status or _derive_outcome_status(current.get("deployment_status"))
        next_reach = (
            int(reach_estimate)
            if reach_estimate is not None
            else int(
                normalized_metrics.get("reach_estimate")
                or current.get("reach_estimate")
                or 0
            )
        )

        execute(
            conn,
            f"""
            UPDATE response_deployments
            SET deployment_status = {ph},
                reach_estimate = {ph},
                delivery_proof_json = {ph}
            WHERE id = {ph} AND tenant_id = {ph}
            """,
            (
                next_status,
                next_reach,
                json.dumps(merged_proof),
                deployment_id,
                get_tenant_id(),
            ),
        )
        conn.commit()

        try:
            record_lineage(
                source_type="deployment",
                source_id=str(deployment_id),
                target_type="deployment_outcome",
                target_id=str(deployment_id),
                operation="observe",
                metadata={"status": next_status, "reach_estimate": next_reach},
            )
            record_audit_event(
                actor_type="system" if analyst_id == "system" else "analyst",
                actor_id=analyst_id,
                role="system" if analyst_id == "system" else "analyst",
                action="ingest_deployment_outcome",
                status="success",
                resource=f"deployment:{deployment_id}",
                detail=f"status={next_status} reach={next_reach}",
            )
        except Exception:
            pass

        return {
            "deployment_id": deployment_id,
            "deployment_status": next_status,
            "reach_estimate": next_reach,
            "proof_keys": sorted(merged_proof.keys()),
        }
    finally:
        return_connection(conn)


def _derive_outcome_status(current_status: str | None) -> str:
    status = str(current_status or "").strip().lower()
    if status.startswith("evaluated:"):
        return current_status or "measured"
    if status in {"sent", "success", "logged", "delivered"}:
        return "delivered"
    return current_status or "observed"


def _normalize_metrics(proof: Dict[str, Any]) -> Dict[str, int]:
    metric_map = {
        "impressions": ("impressions", "views", "view_count"),
        "engagements": ("engagements", "engagement_count", "interactions"),
        "clicks": ("clicks", "click_count"),
        "shares": ("shares", "share_count", "reposts"),
        "comments": ("comments", "comment_count", "replies"),
        "reactions": ("reactions", "reaction_count", "likes"),
        "conversions": ("conversions", "conversion_count"),
    }
    normalized: Dict[str, int] = {}
    for target_key, candidate_keys in metric_map.items():
        value = _first_int(proof, candidate_keys)
        if value is not None:
            normalized[target_key] = value

    reach_estimate = _first_int(proof, ("reach_estimate", "reach", "impressions", "views", "view_count"))
    if reach_estimate is not None:
        normalized["reach_estimate"] = reach_estimate
    return normalized


def _first_int(proof: Dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        value = proof.get(key)
        if value in (None, ""):
            continue
        try:
            return int(value)
        except Exception:
            continue
    return None
