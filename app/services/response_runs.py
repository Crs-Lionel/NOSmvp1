from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.services.research_pack_builder import build_research_pack
from app.services.response_run_manager import (
    ResponseRunManagerError,
    build_rewrite_request,
    validate_manager_gate,
)
from app.services.response_stage_registry import (
    get_stage_contract,
    get_stage_registry,
    previous_stage_name,
)
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection


TERMINAL_STAGE_STATUSES = {"COMPLETED", "FAILED", "BLOCKED", "HOLD"}


class ResponseRunPolicyError(ValueError):
    """Raised when a stage event violates pipeline policy."""


class ResponseRunRewriteError(ValueError):
    """Raised when a rewrite request cannot be created."""


def create_response_run(
    narrative_id: int,
    *,
    initiated_by: str,
    strategy_id: str = "rebuttal",
    mission_type: str | None = None,
    context: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    research_pack = build_research_pack(narrative_id)
    now = datetime.now(timezone.utc).isoformat()
    conn = connect()
    try:
        cursor = conn.execute(
            """
            INSERT INTO response_runs
            (narrative_id, strategy_id, mission_type, initiated_by, run_status, current_stage,
             research_pack_json, context_json, created_at, updated_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                narrative_id,
                strategy_id,
                mission_type,
                initiated_by,
                "IN_PROGRESS",
                "research_pack",
                json.dumps(research_pack),
                json.dumps(context or {}),
                now,
                now,
                get_tenant_id(),
            ),
        )
        conn.commit()
        run_id = int(cursor.lastrowid)
    finally:
        return_connection(conn)

    create_response_run_stage(
        run_id,
        stage_name="research_pack",
        stage_status="COMPLETED",
        actor_id=initiated_by,
        stage_order=1,
        output_payload=research_pack,
        evaluation={"status": "FOUNDATION_READY"},
    )
    return get_response_run(run_id)


def create_response_run_stage(
    run_id: int,
    *,
    stage_name: str,
    stage_status: str,
    actor_id: str,
    stage_order: int = 0,
    attempt_number: int = 1,
    input_payload: Dict[str, Any] | None = None,
    output_payload: Dict[str, Any] | None = None,
    evaluation: Dict[str, Any] | None = None,
    diagnosis: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    normalized_status = str(stage_status or "PENDING").upper()
    contract = get_stage_contract(stage_name)
    if not contract:
        raise ResponseRunPolicyError(f"Unknown stage: {stage_name}")

    run = get_response_run(run_id)
    if not run:
        raise ResponseRunPolicyError(f"Response run not found: {run_id}")

    effective_stage_order = int(stage_order or contract.get("stage_order") or 0)
    if effective_stage_order != int(contract.get("stage_order") or 0):
        raise ResponseRunPolicyError(
            f"Stage {stage_name} must use stage_order={contract.get('stage_order')}"
        )

    _assert_previous_stage_completed(run, stage_name)
    resolved_attempt_number = _resolve_attempt_number(
        run,
        stage_name=stage_name,
        requested_attempt=attempt_number,
        max_retries=int(contract.get("max_retries") or 1),
    )
    _assert_required_outputs(
        stage_name,
        normalized_status,
        output_payload or {},
        required_keys=contract.get("required_output_keys") or [],
    )
    normalized_evaluation, normalized_diagnosis = _normalize_stage_review(
        stage_name=stage_name,
        evaluation=evaluation or {},
        diagnosis=diagnosis or {},
    )

    completed_at = now if normalized_status in TERMINAL_STAGE_STATUSES else None
    conn = connect()
    try:
        cursor = conn.execute(
            """
            INSERT INTO response_run_stages
            (run_id, stage_name, stage_order, attempt_number, stage_status, actor_id,
             input_json, output_json, evaluation_json, diagnosis_json, started_at, completed_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                stage_name,
                effective_stage_order,
                resolved_attempt_number,
                normalized_status,
                actor_id,
                json.dumps(input_payload or {}),
                json.dumps(output_payload or {}),
                json.dumps(normalized_evaluation),
                json.dumps(normalized_diagnosis),
                now,
                completed_at,
                get_tenant_id(),
            ),
        )
        _update_run_status(
            conn,
            run_id=run_id,
            current_stage=stage_name,
            stage_status=normalized_status,
            updated_at=now,
            completed_at=completed_at,
        )
        conn.commit()
        stage_id = int(cursor.lastrowid)
    finally:
        return_connection(conn)
    return get_response_run_stage(stage_id)


def get_response_stage_registry() -> Dict[str, Any]:
    return get_stage_registry()


def request_stage_rewrite(
    run_id: int,
    *,
    stage_name: str,
    requested_by: str,
    reason_codes: List[str] | None = None,
    instruction: str | None = None,
) -> Dict[str, Any]:
    run = get_response_run(run_id)
    if not run:
        raise ResponseRunRewriteError(f"Response run not found: {run_id}")

    latest_stage = _latest_stage_for_name(run, stage_name)
    if not latest_stage:
        raise ResponseRunRewriteError(
            f"Cannot request rewrite for stage with no prior attempt: {stage_name}"
        )

    try:
        diagnosis = build_rewrite_request(
            stage_name=stage_name,
            requested_by=requested_by,
            reason_codes=reason_codes,
            instruction=instruction,
        )
    except ResponseRunManagerError as exc:
        raise ResponseRunRewriteError(str(exc))

    return create_response_run_stage(
        run_id,
        stage_name=stage_name,
        stage_status="PENDING",
        actor_id=requested_by,
        stage_order=int(latest_stage.get("stage_order") or 0),
        attempt_number=int(latest_stage.get("attempt_number") or 0) + 1,
        input_payload={"rewrite_from_attempt": latest_stage.get("attempt_number")},
        evaluation={"manager_verdict": "REWRITE"},
        diagnosis=diagnosis,
    )


def list_response_runs(narrative_id: int, limit: int = 20) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, narrative_id, strategy_id, mission_type, initiated_by, run_status, current_stage,
                   research_pack_json, context_json, created_at, updated_at, completed_at
            FROM response_runs
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (narrative_id, get_tenant_id(), limit),
        ).fetchall()
    finally:
        return_connection(conn)
    run_ids = [int(row["id"]) for row in rows]
    return [get_response_run(run_id) for run_id in run_ids]


def get_response_run(run_id: int) -> Dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT id, narrative_id, strategy_id, mission_type, initiated_by, run_status, current_stage,
                   research_pack_json, context_json, created_at, updated_at, completed_at
            FROM response_runs
            WHERE id = ? AND tenant_id = ?
            LIMIT 1
            """,
            (run_id, get_tenant_id()),
        ).fetchone()
        if not row:
            return {}
        stages = conn.execute(
            """
            SELECT id, run_id, stage_name, stage_order, attempt_number, stage_status, actor_id,
                   input_json, output_json, evaluation_json, diagnosis_json, started_at, completed_at
            FROM response_run_stages
            WHERE run_id = ? AND tenant_id = ?
            ORDER BY stage_order ASC, started_at ASC, id ASC
            """,
            (run_id, get_tenant_id()),
        ).fetchall()
    finally:
        return_connection(conn)
    run = _decode_run_row(dict(row))
    run["stages"] = [_decode_stage_row(dict(stage)) for stage in stages]
    run["summary"] = {
        "stage_count": len(run["stages"]),
        "completed_stages": sum(1 for stage in run["stages"] if stage.get("stage_status") == "COMPLETED"),
        "failed_stages": sum(1 for stage in run["stages"] if stage.get("stage_status") == "FAILED"),
    }
    return run


def get_response_run_stage(stage_id: int) -> Dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT id, run_id, stage_name, stage_order, attempt_number, stage_status, actor_id,
                   input_json, output_json, evaluation_json, diagnosis_json, started_at, completed_at
            FROM response_run_stages
            WHERE id = ? AND tenant_id = ?
            LIMIT 1
            """,
            (stage_id, get_tenant_id()),
        ).fetchone()
    finally:
        return_connection(conn)
    return _decode_stage_row(dict(row)) if row else {}


def _update_run_status(conn, *, run_id: int, current_stage: str, stage_status: str, updated_at: str, completed_at: str | None):
    run_status = {
        "COMPLETED": "IN_PROGRESS",
        "FAILED": "FAILED",
        "BLOCKED": "HOLD",
        "HOLD": "HOLD",
    }.get(stage_status, "IN_PROGRESS")
    if current_stage == "final_package" and stage_status == "COMPLETED":
        run_status = "COMPLETED"
    conn.execute(
        """
        UPDATE response_runs
        SET current_stage = ?, run_status = ?, updated_at = ?, completed_at = COALESCE(?, completed_at)
        WHERE id = ? AND tenant_id = ?
        """,
        (current_stage, run_status, updated_at, completed_at, run_id, get_tenant_id()),
    )


def _normalize_stage_review(
    *,
    stage_name: str,
    evaluation: Dict[str, Any],
    diagnosis: Dict[str, Any],
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    if stage_name != "evaluation_gate":
        return evaluation, diagnosis
    try:
        normalized = validate_manager_gate(evaluation, diagnosis)
    except ResponseRunManagerError as exc:
        raise ResponseRunPolicyError(str(exc))
    return normalized["evaluation"], normalized["diagnosis"]


def _latest_stage_for_name(run: Dict[str, Any], stage_name: str) -> Dict[str, Any]:
    matches = [
        stage for stage in (run.get("stages") or [])
        if str(stage.get("stage_name")) == stage_name
    ]
    if not matches:
        return {}
    return sorted(
        matches,
        key=lambda stage: (int(stage.get("attempt_number") or 0), int(stage.get("id") or 0)),
    )[-1]


def _assert_previous_stage_completed(run: Dict[str, Any], stage_name: str) -> None:
    prior_stage = previous_stage_name(stage_name)
    if not prior_stage:
        return
    stages = run.get("stages") or []
    prior_completed = any(
        str(stage.get("stage_name")) == prior_stage and str(stage.get("stage_status")) == "COMPLETED"
        for stage in stages
    )
    if not prior_completed:
        raise ResponseRunPolicyError(
            f"Stage {stage_name} requires prior completed stage: {prior_stage}"
        )


def _resolve_attempt_number(
    run: Dict[str, Any],
    *,
    stage_name: str,
    requested_attempt: int,
    max_retries: int,
) -> int:
    prior_attempts = [
        int(stage.get("attempt_number") or 0)
        for stage in run.get("stages") or []
        if str(stage.get("stage_name")) == stage_name
    ]
    next_attempt = (max(prior_attempts) if prior_attempts else 0) + 1
    resolved_attempt = int(requested_attempt or next_attempt)
    if resolved_attempt != next_attempt:
        raise ResponseRunPolicyError(
            f"Stage {stage_name} must use attempt_number={next_attempt}"
        )
    if resolved_attempt > max_retries:
        raise ResponseRunPolicyError(
            f"Stage {stage_name} exceeded retry budget ({max_retries})"
        )
    return resolved_attempt


def _assert_required_outputs(
    stage_name: str,
    stage_status: str,
    output_payload: Dict[str, Any],
    *,
    required_keys: List[str],
) -> None:
    if stage_status != "COMPLETED":
        return
    missing = [key for key in required_keys if key not in output_payload]
    if missing:
        raise ResponseRunPolicyError(
            f"Stage {stage_name} missing required output keys: {', '.join(missing)}"
        )


def _decode_json(value: Any) -> Dict[str, Any]:
    try:
        return json.loads(value or "{}")
    except Exception:
        return {}


def _decode_run_row(row: Dict[str, Any]) -> Dict[str, Any]:
    row["research_pack"] = _decode_json(row.pop("research_pack_json", None))
    row["context"] = _decode_json(row.pop("context_json", None))
    return row


def _decode_stage_row(row: Dict[str, Any]) -> Dict[str, Any]:
    row["input_payload"] = _decode_json(row.pop("input_json", None))
    row["output_payload"] = _decode_json(row.pop("output_json", None))
    row["evaluation"] = _decode_json(row.pop("evaluation_json", None))
    row["diagnosis"] = _decode_json(row.pop("diagnosis_json", None))
    return row
