from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.storage.content_repository import create_content_format
from app.storage.lineage_repository import OP_GENERATE, record_lineage
from app.storage.narrative_ops_repository import create_response_record
from app.services.response_runs import get_response_run, get_response_run_stage
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection


COMPONENT_TYPES = {"hook", "body", "cta"}


class ResponseComponentError(ValueError):
    """Raised when component creation or assembly is invalid."""


def create_response_component(
    run_id: int,
    *,
    stage_name: str,
    component_type: str,
    component_key: str,
    content: str,
    created_by: str,
    source_stage_id: int | None = None,
    score: Dict[str, Any] | None = None,
    failure_reasons: List[str] | None = None,
) -> Dict[str, Any]:
    run = get_response_run(run_id)
    if not run:
        raise ResponseComponentError(f"Response run not found: {run_id}")

    normalized_type = str(component_type or "").strip().lower()
    if normalized_type not in COMPONENT_TYPES:
        raise ResponseComponentError(f"component_type must be one of {sorted(COMPONENT_TYPES)}")
    normalized_key = str(component_key or "").strip()
    if not normalized_key:
        raise ResponseComponentError("component_key is required")
    if not str(content or "").strip():
        raise ResponseComponentError("content is required")

    if source_stage_id:
        stage = get_response_run_stage(source_stage_id)
        if not stage or int(stage.get("run_id") or 0) != int(run_id):
            raise ResponseComponentError("source_stage_id must belong to the same response run")

    version = _next_component_version(run_id, normalized_type, normalized_key)
    score_payload = score or evaluate_response_component(content, normalized_type)
    failure_reason_payload = failure_reasons or score_payload.get("failure_reasons") or []
    now = datetime.now(timezone.utc).isoformat()
    conn = connect()
    try:
        cursor = conn.execute(
            """
            INSERT INTO response_run_components
            (run_id, stage_name, component_type, component_key, content, score_json,
             failure_reasons_json, source_stage_id, version, created_by, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                stage_name,
                normalized_type,
                normalized_key,
                content,
                json.dumps(score_payload),
                json.dumps(failure_reason_payload),
                source_stage_id,
                version,
                created_by,
                now,
                get_tenant_id(),
            ),
        )
        conn.commit()
        component_id = int(cursor.lastrowid)
    finally:
        return_connection(conn)
    return get_response_component(component_id)


def list_response_components(run_id: int) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, run_id, stage_name, component_type, component_key, content, score_json,
                   failure_reasons_json, source_stage_id, version, created_by, created_at
            FROM response_run_components
            WHERE run_id = ? AND tenant_id = ?
            ORDER BY component_type ASC, component_key ASC, version DESC, id DESC
            """,
            (run_id, get_tenant_id()),
        ).fetchall()
    finally:
        return_connection(conn)
    return [_decode_component_row(dict(row)) for row in rows]


def get_response_component(component_id: int) -> Dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT id, run_id, stage_name, component_type, component_key, content, score_json,
                   failure_reasons_json, source_stage_id, version, created_by, created_at
            FROM response_run_components
            WHERE id = ? AND tenant_id = ?
            LIMIT 1
            """,
            (component_id, get_tenant_id()),
        ).fetchone()
    finally:
        return_connection(conn)
    return _decode_component_row(dict(row)) if row else {}


def evaluate_response_component(content: str, component_type: str) -> Dict[str, Any]:
    text = str(content or "").strip()
    normalized_type = str(component_type or "").strip().lower()
    if normalized_type not in COMPONENT_TYPES:
        raise ResponseComponentError(f"component_type must be one of {sorted(COMPONENT_TYPES)}")

    word_count = len(text.split())
    numeric_claims = len(re.findall(r"\b\d[\d,\.%]*\b", text))
    clarity = _score_clarity(text, word_count)
    sharpness = _score_sharpness(text)
    grounding = _score_grounding_proxy(text, numeric_claims)
    overall = round((clarity + sharpness + grounding) / 3, 2)
    failure_reasons = []
    if clarity < 0.55:
        failure_reasons.append("LOW_CLARITY")
    if sharpness < 0.55:
        failure_reasons.append("WEAK_IMPACT")
    if grounding < 0.55:
        failure_reasons.append("LOW_GROUNDING")

    guidance = {
        "hook": "The hook should be immediate, sharp, and evidence-aware.",
        "body": "The body should carry the key facts without filler.",
        "cta": "The CTA should be concise, actionable, and channel-safe.",
    }[normalized_type]

    return {
        "component_type": normalized_type,
        "word_count": word_count,
        "numeric_claims": numeric_claims,
        "clarity_score": clarity,
        "sharpness_score": sharpness,
        "grounding_score": grounding,
        "overall_score": overall,
        "failure_reasons": failure_reasons,
        "review_guidance": guidance,
    }


def assemble_response_components(
    run_id: int,
    *,
    assembled_by: str,
    format_type: str = "statement",
) -> Dict[str, Any]:
    run = get_response_run(run_id)
    if not run:
        raise ResponseComponentError(f"Response run not found: {run_id}")

    components = list_response_components(run_id)
    latest = _latest_components_by_type(components)
    missing = [name for name in ("hook", "body", "cta") if name not in latest]
    if missing:
        raise ResponseComponentError(
            f"Cannot assemble package; missing component types: {', '.join(missing)}"
        )

    package_text = "\n\n".join(
        [
            latest["hook"]["content"].strip(),
            latest["body"]["content"].strip(),
            latest["cta"]["content"].strip(),
        ]
    ).strip()
    package = {
        "run_id": run_id,
        "format_type": format_type,
        "assembled_by": assembled_by,
        "assembled_at": datetime.now(timezone.utc).isoformat(),
        "content": package_text,
        "components": {
            key: {
                "id": value.get("id"),
                "component_key": value.get("component_key"),
                "version": value.get("version"),
                "overall_score": (value.get("score") or {}).get("overall_score"),
            }
            for key, value in latest.items()
        },
        "build_trace": export_response_build_trace(run_id),
    }
    return package


def rewrite_response_component(
    component_id: int,
    *,
    rewritten_by: str,
    updated_content: str,
    reason_codes: List[str] | None = None,
    instruction: str | None = None,
) -> Dict[str, Any]:
    component = get_response_component(component_id)
    if not component:
        raise ResponseComponentError(f"Response component not found: {component_id}")
    content = str(updated_content or "").strip()
    if not content:
        raise ResponseComponentError("updated_content is required for component rewrite")

    score = evaluate_response_component(content, str(component.get("component_type")))
    failures = list(reason_codes or score.get("failure_reasons") or [])
    rewritten = create_response_component(
        int(component.get("run_id") or 0),
        stage_name=str(component.get("stage_name") or "component_rewrite"),
        component_type=str(component.get("component_type")),
        component_key=str(component.get("component_key")),
        content=content,
        created_by=rewritten_by,
        source_stage_id=component.get("source_stage_id"),
        score=score,
        failure_reasons=failures,
    )
    rewritten["rewrite_meta"] = {
        "rewritten_from_component_id": component_id,
        "instruction": (instruction or "").strip(),
        "reason_codes": failures,
    }
    return rewritten


def materialize_final_asset(
    run_id: int,
    *,
    materialized_by: str,
    format_type: str = "statement",
    strategy_id: str | None = None,
) -> Dict[str, Any]:
    run = get_response_run(run_id)
    if not run:
        raise ResponseComponentError(f"Response run not found: {run_id}")

    package = assemble_response_components(
        run_id,
        assembled_by=materialized_by,
        format_type=format_type,
    )
    narrative_id = int(run.get("narrative_id") or 0)
    if not narrative_id:
        raise ResponseComponentError("Response run is missing narrative_id")

    final_strategy_id = str(strategy_id or run.get("strategy_id") or "rebuttal")
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text=package.get("content", ""),
        status="generated_from_response_run",
    )
    format_id = create_content_format(
        narrative_id=narrative_id,
        response_id=response_id,
        format_type=format_type,
        content=package.get("content", ""),
        word_count=len(str(package.get("content") or "").split()),
        char_count=len(str(package.get("content") or "")),
        quality_score=_assembled_quality_score(package),
        generation_trace_json=json.dumps(
            {
                "source": "response_run_components",
                "response_run_id": run_id,
                "build_trace_summary": package.get("build_trace", {}).get("summary", {}),
                "materialized_by": materialized_by,
                "strategy_id": final_strategy_id,
            }
        ),
        factual_review_status="READY_FOR_REVIEW",
        factual_review_notes="Materialized from staged response components; analyst approval still required.",
        strategy_id=final_strategy_id,
    )

    record_lineage(
        source_type="response_run",
        source_id=str(run_id),
        target_type="response",
        target_id=str(response_id),
        operation=OP_GENERATE,
        actor_id=materialized_by,
        metadata={"strategy_id": final_strategy_id},
    )
    record_lineage(
        source_type="response_run",
        source_id=str(run_id),
        target_type="content_format",
        target_id=str(format_id),
        operation=OP_GENERATE,
        actor_id=materialized_by,
        metadata={"format_type": format_type, "response_id": response_id},
    )
    for component in list_response_components(run_id):
        record_lineage(
            source_type="response_run_component",
            source_id=str(component.get("id")),
            target_type="content_format",
            target_id=str(format_id),
            operation=OP_GENERATE,
            actor_id=materialized_by,
            metadata={"component_type": component.get("component_type"), "version": component.get("version")},
        )

    return {
        "run_id": run_id,
        "narrative_id": narrative_id,
        "response_id": response_id,
        "format_id": format_id,
        "format_type": format_type,
        "strategy_id": final_strategy_id,
        "content_preview": str(package.get("content") or "")[:220],
        "build_trace_summary": package.get("build_trace", {}).get("summary", {}),
    }


def export_response_build_trace(run_id: int) -> Dict[str, Any]:
    run = get_response_run(run_id)
    if not run:
        raise ResponseComponentError(f"Response run not found: {run_id}")
    components = list_response_components(run_id)
    deployment_history = _load_deployment_history(int(run.get("narrative_id") or 0))
    return {
        "run": {
            "id": run.get("id"),
            "narrative_id": run.get("narrative_id"),
            "strategy_id": run.get("strategy_id"),
            "run_status": run.get("run_status"),
            "current_stage": run.get("current_stage"),
        },
        "research_pack": run.get("research_pack") or {},
        "stages": run.get("stages") or [],
        "components": components,
        "deployment_history": deployment_history,
        "summary": {
            "stage_count": len(run.get("stages") or []),
            "component_count": len(components),
            "component_types": sorted({item.get("component_type") for item in components if item.get("component_type")}),
            "deployment_count": len(deployment_history),
        },
    }


def synthesize_components_from_run(run_id: int, *, created_by: str) -> List[Dict[str, Any]]:
    run = get_response_run(run_id)
    if not run:
        raise ResponseComponentError(f"Response run not found: {run_id}")

    created: List[Dict[str, Any]] = []
    stage_map = {
        "hook_generation": ("hook", "hooks"),
        "body_generation": ("body", "body_blocks"),
        "cta_generation": ("cta", "cta_options"),
    }
    for stage_name, (component_type, payload_key) in stage_map.items():
        latest_stage = _latest_stage_by_name(run, stage_name)
        if not latest_stage or str(latest_stage.get("stage_status")) != "COMPLETED":
            continue
        values = latest_stage.get("output_payload", {}).get(payload_key) or []
        for index, value in enumerate(values[:3], start=1):
            text = str(value or "").strip()
            if not text:
                continue
            created.append(
                create_response_component(
                    run_id,
                    stage_name=stage_name,
                    component_type=component_type,
                    component_key=f"{component_type}_{index}",
                    content=text,
                    created_by=created_by,
                    source_stage_id=int(latest_stage.get("id") or 0) or None,
                )
            )
    return created


def _next_component_version(run_id: int, component_type: str, component_key: str) -> int:
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT COALESCE(MAX(version), 0) AS version
            FROM response_run_components
            WHERE run_id = ? AND component_type = ? AND component_key = ? AND tenant_id = ?
            """,
            (run_id, component_type, component_key, get_tenant_id()),
        ).fetchone()
    finally:
        return_connection(conn)
    current = int(row["version"] or 0) if row else 0
    return current + 1


def _latest_components_by_type(components: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for item in sorted(
        components,
        key=lambda row: (int(row.get("version") or 0), int(row.get("id") or 0)),
    ):
        latest[str(item.get("component_type"))] = item
    return latest


def _latest_stage_by_name(run: Dict[str, Any], stage_name: str) -> Dict[str, Any]:
    matches = [
        stage for stage in (run.get("stages") or [])
        if str(stage.get("stage_name")) == stage_name
    ]
    if not matches:
        return {}
    return sorted(
        matches,
        key=lambda row: (int(row.get("attempt_number") or 0), int(row.get("id") or 0)),
    )[-1]


def _assembled_quality_score(package: Dict[str, Any]) -> float:
    component_scores = [
        float((item.get("overall_score") or 0.0))
        for item in (package.get("components") or {}).values()
    ]
    if not component_scores:
        return 0.5
    return round(sum(component_scores) / len(component_scores), 4)


def _load_deployment_history(narrative_id: int) -> List[Dict[str, Any]]:
    if not narrative_id:
        return []
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, response_id, channel, deployment_status, reach_estimate, created_at
            FROM response_deployments
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT 20
            """,
            (narrative_id, get_tenant_id()),
        ).fetchall()
    finally:
        return_connection(conn)
    return [dict(row) for row in rows]


def _decode_json(value: Any) -> Any:
    try:
        return json.loads(value or "[]")
    except Exception:
        return [] if str(value or "").startswith("[") else {}


def _decode_component_row(row: Dict[str, Any]) -> Dict[str, Any]:
    row["score"] = _decode_json(row.pop("score_json", None))
    row["failure_reasons"] = _decode_json(row.pop("failure_reasons_json", None))
    return row


def _score_clarity(text: str, word_count: int) -> float:
    if not text:
        return 0.0
    if word_count <= 3:
        return 0.45
    if word_count <= 25:
        return 0.9
    if word_count <= 80:
        return 0.75
    if word_count <= 140:
        return 0.62
    return 0.48


def _score_sharpness(text: str) -> float:
    if not text:
        return 0.0
    emphasis = 0.2 if any(token in text for token in ("!", "?", ":")) else 0.0
    action_words = sum(1 for token in ("act", "verify", "share", "check", "see", "know") if token in text.lower())
    return round(min(1.0, 0.45 + emphasis + (action_words * 0.08)), 2)


def _score_grounding_proxy(text: str, numeric_claims: int) -> float:
    if not text:
        return 0.0
    grounding_markers = sum(
        1 for token in ("because", "evidence", "fact", "source", "reported", "documented")
        if token in text.lower()
    )
    score = 0.45 + (grounding_markers * 0.1)
    if numeric_claims:
        score -= min(0.25, numeric_claims * 0.08)
    return round(max(0.0, min(1.0, score)), 2)
