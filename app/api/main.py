from typing import Optional

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.config.settings import get_settings, validate_runtime_config
from app.schemas.api import (
    AdminActionResponse,
    AdminQueueClearRequest,
    ApiEnvelope,
    AuditLogRecordModel,
    DeployResponseRequest,
    DeploymentRecordModel,
    GenerateResponseRequest,
    NarrativeRecordModel,
    NTICalibrationResponse,
    NTIFeedbackResponse,
    NTIScoreListResponse,
    NTIWeightsResponse,
    ResponseRecordModel,
    WebhookEventRequest,
    WorkerHeartbeatModel,
)
from app.schemas.events import CollectorRunRecord
from app.pipeline.ingestion_pipeline import run_ingestion_async
from app.deployment.deploy_responses import deploy_response
from app.response.counter_narrative import generate_response
from app.services.auth import (
    api_key_role,
    audit_auth_attempt,
    clear_auth_failures,
    credentials_match,
    get_auth_retry_after,
    is_dashboard_auth_required,
    record_auth_failure,
)
from app.services.tenant_context import (
    get_tenant_id,
    is_multi_tenant_enabled,
    make_tenant_middleware,
    resolve_tenant_from_key_hash,
    set_tenant_id,
    tenant_clause,
    DEFAULT_TENANT_ID,
)
from app.services.monitoring import build_monitoring_snapshot, publish_alerts, write_monitoring_snapshot
from app.services.queue_provider import get_queue_provider
from app.services.runtime_capabilities import get_runtime_capabilities
from app.services.tracing import start_trace
from app.storage.audit_repository import get_recent_audit_events
from app.storage.dead_letter_repository import get_recent_dead_letters
from app.storage.narrative_repository import get_activity_frame, get_unclassified_activity
from app.storage.run_history_repository import get_recent_collector_runs
from app.storage.narrative_ops_repository import (
    create_deployment_record,
    create_narrative_record,
    create_response_record,
    list_generated_narratives,
    list_generated_responses,
    list_response_deployments,
)
from app.storage.worker_state_repository import get_worker_state
from app.storage.entity_repository import get_top_entities, get_entity_events, count_entities
from app.services.source_reliability import get_all_reliability, get_reliability
from app.services.circuit_breaker import all_breaker_states
from app.intelligence.cib_detector import get_cib_flagged_events, run_cib_scan
from app.intelligence.nti import get_nti_score, list_nti_scores
from app.services.nti_calibration import (
    get_active_weights,
    list_weight_sets,
    save_weight_set,
    activate_weight_set,
    record_analyst_feedback,
    get_feedback_summary,
    suggest_weight_adjustments,
)


security = HTTPBasic(auto_error=False)


def _rate_limit_key(request: Request) -> str:
    if is_multi_tenant_enabled():
        tenant_id = get_tenant_id()
        if tenant_id:
            return f"tenant:{tenant_id}"
    return get_remote_address(request)


limiter = Limiter(key_func=_rate_limit_key)
app = FastAPI(
    title="Narrative-OS API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

_settings = get_settings()
_cors_origins = [o.strip() for o in _settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "X-API-Key", "X-Correlation-Id", "Content-Type"],
)
app.middleware("http")(make_tenant_middleware())


class DsarDeleteRequest(BaseModel):
    entity_ref: str
    analyst_id: str
    dry_run: bool = True


class NarrativeAnnotationRequest(BaseModel):
    analyst_id: str
    note: str


class InvestigationSnapshotRequest(BaseModel):
    analyst_id: str
    title: str


class ResponseRunCreateRequest(BaseModel):
    initiated_by: str = "dashboard"
    strategy_id: str = "rebuttal"
    mission_type: str | None = None
    context: dict = {}


class ResponseRunStageRequest(BaseModel):
    stage_name: str
    stage_status: str
    actor_id: str = "dashboard"
    stage_order: int = 0
    attempt_number: int = 1
    input_payload: dict = {}
    output_payload: dict = {}
    evaluation: dict = {}
    diagnosis: dict = {}


class ResponseRunRewriteRequest(BaseModel):
    requested_by: str = "dashboard"
    reason_codes: list[str] = []
    instruction: str | None = None


class ResponseComponentRequest(BaseModel):
    stage_name: str
    component_type: str
    component_key: str
    content: str
    created_by: str = "dashboard"
    source_stage_id: int | None = None
    score: dict = {}
    failure_reasons: list[str] = []


class ResponseAssembleRequest(BaseModel):
    assembled_by: str = "dashboard"
    format_type: str = "statement"


class ResponseComponentRewriteRequest(BaseModel):
    rewritten_by: str = "dashboard"
    updated_content: str
    reason_codes: list[str] = []
    instruction: str | None = None


class ApprovalCheckRequest(BaseModel):
    action: str = "approve"
    analyst_id: str = "analyst"
    note: str = ""


def _authorized_role(
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(security),
    x_api_key: str | None = Header(default=None),
):
    settings = get_settings()
    auth_identifier = f"api:{get_remote_address(request)}"
    retry_after = get_auth_retry_after(auth_identifier)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed authentication attempts",
            headers={"Retry-After": str(retry_after)},
        )

    if not is_dashboard_auth_required():
        request.state.tenant_id = DEFAULT_TENANT_ID
        return "admin"

    role = api_key_role(x_api_key)
    if role:
        clear_auth_failures(auth_identifier)
        # Resolve tenant from API key (falls back to default in single-tenant mode)
        import hashlib
        key_hash = hashlib.sha256(x_api_key.encode()).hexdigest() if x_api_key else ""
        tenant_id = resolve_tenant_from_key_hash(key_hash) or DEFAULT_TENANT_ID
        request.state.tenant_id = tenant_id
        audit_auth_attempt(
            actor_type="api_key",
            actor_id="api-key",
            role=role,
            status="success",
            resource="api",
            detail="API key authentication",
        )
        return role

    if credentials is None:
        record_auth_failure(auth_identifier)
        audit_auth_attempt(
            actor_type="anonymous",
            actor_id="unknown",
            role="anonymous",
            status="denied",
            resource="api",
            detail="Missing credentials",
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if not credentials_match(
        credentials.username,
        credentials.password,
        settings.dashboard_username,
        settings.dashboard_password,
    ):
        record_auth_failure(auth_identifier)
        audit_auth_attempt(
            actor_type="basic",
            actor_id=credentials.username or "unknown",
            role="unknown",
            status="denied",
            resource="api",
            detail="Invalid credentials",
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    clear_auth_failures(auth_identifier)
    audit_auth_attempt(
        actor_type="basic",
        actor_id=credentials.username,
        role="admin",
        status="success",
        resource="api",
        detail="Basic authentication",
    )
    request.state.tenant_id = DEFAULT_TENANT_ID
    return "admin"


def _require_admin(role: str = Depends(_authorized_role)):
    if role != "admin":
        audit_auth_attempt(
            actor_type="api",
            actor_id="admin-check",
            role=role,
            status="denied",
            resource="api_admin",
            detail="Admin access required",
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return role


def _response_envelope(items, *, limit: int, offset: int, total: int, filters: dict | None = None):
    return ApiEnvelope(
        items=items,
        pagination={
            "limit": limit,
            "offset": offset,
            "count": len(items),
            "total": total,
            "has_more": offset + len(items) < total,
            "next_offset": offset + len(items) if offset + len(items) < total else None,
        },
        filters=filters or {},
    ).model_dump(mode="json")


def _data_envelope(data: dict):
    return data


@app.middleware("http")
async def trace_requests(request, call_next):
    correlation_id = request.headers.get("X-Correlation-Id")
    with start_trace(correlation_id=correlation_id):
        response = await call_next(request)
        return response


def _rate_limit() -> str:
    return f"{get_settings().rate_limit_per_minute}/minute"


@app.get("/api/v1/health")
@limiter.limit(_rate_limit)
def health(request: Request, _: str = Depends(_authorized_role)):
    validate_runtime_config(require_openrouter=False, require_dashboard_credentials=False)
    snapshot = build_monitoring_snapshot()
    try:
        from app.services.circuit_breaker import all_breaker_states
        from app.services.rate_limiter import all_bucket_stats
        snapshot["circuit_breakers"] = all_breaker_states()
        snapshot["rate_limiter_tokens"] = all_bucket_stats()
    except Exception:
        pass
    # Cert lifecycle check — warn if expiring within 30 days
    try:
        from app.services.node_identity import get_node_identity
        identity = get_node_identity()
        snapshot["cert_expiring_soon"] = identity.is_expiring_soon()
        snapshot["cert_expires_at"] = identity.expires_at[:10]
        if identity.is_expiring_soon():
            from app.services.node_identity import rotate_node_identity
            rotate_node_identity()
            snapshot["cert_rotated"] = True
    except Exception:
        pass
    return snapshot


@app.get("/api/v1/node/identity", tags=["system"])
@limiter.limit(_rate_limit)
def node_identity(request: Request, _: str = Depends(_authorized_role)):
    """Return this node's public identity: node_id, cert fingerprint (last 8 chars), and deployment mode."""
    import os
    from app.services.node_identity import get_node_identity

    try:
        identity = get_node_identity()
        cert_fp = identity.node_id[-8:] if identity.node_id else "unknown"
        return {
            "node_id": identity.node_id,
            "cert_fingerprint": cert_fp,
            "deployment_mode": os.environ.get("DEPLOYMENT_MODE", identity.environment),
            "issued_at": identity.issued_at,
            "expires_at": identity.expires_at,
            "expiring_soon": identity.is_expiring_soon(),
        }
    except Exception as exc:
        return {"error": str(exc), "node_id": None}


@app.get("/api/v1/runtime/capabilities")
@limiter.limit(_rate_limit)
def runtime_capabilities(request: Request, _: str = Depends(_authorized_role)):
    return _response_envelope(
        [get_runtime_capabilities()],
        limit=1,
        offset=0,
        total=1,
    )


@app.get("/api/v1/runtime/claims")
@limiter.limit(_rate_limit)
def runtime_claims(request: Request, _: str = Depends(_authorized_role)):
    from app.services.claims_registry import get_claims_registry

    return _response_envelope(
        [get_claims_registry()],
        limit=1,
        offset=0,
        total=1,
    )


@app.get("/api/v1/product/mission-templates")
@limiter.limit(_rate_limit)
def product_mission_templates(request: Request, _: str = Depends(_authorized_role)):
    from app.services.mission_templates import get_mission_templates

    return _data_envelope(get_mission_templates())


@app.get("/api/v1/product/demo-storyboards")
@limiter.limit(_rate_limit)
def product_demo_storyboards(request: Request, _: str = Depends(_authorized_role)):
    from app.services.demo_storyboards import get_demo_storyboards

    return _data_envelope(get_demo_storyboards())


@app.get("/api/v1/product/proof-points")
@limiter.limit(_rate_limit)
def product_proof_points(request: Request, _: str = Depends(_authorized_role)):
    from app.services.proof_points import get_proof_points

    return _data_envelope(get_proof_points())


@app.get("/api/v1/product/measurement-validation")
@limiter.limit(_rate_limit)
def product_measurement_validation(request: Request, _: str = Depends(_authorized_role)):
    from app.services.measurement_validation import get_measurement_validation_plan

    return _data_envelope(get_measurement_validation_plan())


@app.get("/api/v1/trust/scorecards")
@limiter.limit(_rate_limit)
def trust_scorecards(request: Request, _: str = Depends(_authorized_role)):
    from app.services.trust_scorecards import get_trust_scorecards

    return _data_envelope(get_trust_scorecards())


@app.get("/api/v1/governance/retention")
@limiter.limit(_rate_limit)
def governance_retention(request: Request, _: str = Depends(_require_admin)):
    from app.services.trust_scorecards import get_retention_governance_status

    return _data_envelope(get_retention_governance_status())


@app.get("/api/v1/sources/catalog")
@limiter.limit(_rate_limit)
def source_catalog(request: Request, _: str = Depends(_authorized_role)):
    capabilities = get_runtime_capabilities()
    return _data_envelope(
        {
            "summary": capabilities.get("catalog_summary", {}),
            "sources": capabilities.get("collectors", []),
        }
    )


@app.get("/api/v1/responses/catalog")
@limiter.limit(_rate_limit)
def response_catalog(request: Request, _: str = Depends(_authorized_role)):
    from app.services.response_catalog import get_response_catalog
    from app.services.response_policy import get_tone_policy_profiles

    catalog = get_response_catalog()
    catalog["tone_policy_profiles"] = get_tone_policy_profiles()
    return _data_envelope(catalog)


@app.get("/api/v1/events")
@limiter.limit(_rate_limit)
def list_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=5000),
    source: str | None = Query(default=None),
    storage_table: str | None = Query(default=None),
    _: str = Depends(_authorized_role),
):
    frame, total = get_activity_frame(limit=limit, offset=offset, source=source, storage_table=storage_table)
    return _response_envelope(
        frame.fillna("").to_dict(orient="records"),
        limit=limit,
        offset=offset,
        total=total,
        filters={"source": source, "storage_table": storage_table},
    )


@app.get("/api/v1/events/unclassified")
@limiter.limit(_rate_limit)
def list_unclassified_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=5000),
    source: str | None = Query(default=None),
    _: str = Depends(_authorized_role),
):
    frame, total = get_unclassified_activity(limit=limit, offset=offset, source=source)
    return _response_envelope(
        frame.fillna("").to_dict(orient="records"),
        limit=limit,
        offset=offset,
        total=total,
        filters={"source": source, "analysis": "unclassified"},
    )


@app.get("/api/v1/runs")
@limiter.limit(_rate_limit)
def list_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    status_filter: str | None = Query(default=None, alias="status"),
    _: str = Depends(_authorized_role),
):
    frame, total = get_recent_collector_runs(limit=limit, offset=offset, status_filter=status_filter)
    items = [
        CollectorRunRecord.model_validate(record).model_dump(mode="json")
        for record in frame.fillna("").to_dict(orient="records")
    ]
    return _response_envelope(
        items,
        limit=limit,
        offset=offset,
        total=total,
        filters={"status": status_filter},
    )


@app.get("/api/v1/entities")
@limiter.limit(_rate_limit)
def list_entities(
    request: Request,
    entity_type: str | None = Query(default=None, description="Filter by type: PERSON, ORG, GPE, LOC, EVENT, MISC"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=10000),
    _: str = Depends(_authorized_role),
):
    """Return top entities ranked by mention count across all ingested events."""
    try:
        entities = get_top_entities(entity_type=entity_type, limit=limit, offset=offset)
        total = count_entities(entity_type=entity_type)
    except Exception:
        entities, total = [], 0
    return _response_envelope(entities, limit=limit, offset=offset, total=total,
                              filters={"entity_type": entity_type})


@app.get("/api/v1/entities/{entity_id}/events")
@limiter.limit(_rate_limit)
def get_entity_event_history(
    request: Request,
    entity_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    _: str = Depends(_authorized_role),
):
    """Return events associated with a specific entity."""
    try:
        events = get_entity_events(entity_id=entity_id, limit=limit)
    except Exception:
        events = []
    return _response_envelope(events, limit=limit, offset=0, total=len(events))


@app.get("/api/v1/dead-letters")
@limiter.limit(_rate_limit)
def list_dead_letters(
    request: Request,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    _: str = Depends(_require_admin),
):
    frame, total = get_recent_dead_letters(limit=limit, offset=offset)
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="dead_letters",
        detail=f"limit={limit}, offset={offset}",
    )
    return _response_envelope(
        frame.fillna("").to_dict(orient="records"),
        limit=limit,
        offset=offset,
        total=total,
    )


@app.get("/api/v1/audit")
@limiter.limit(_rate_limit)
def list_audit_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    _: str = Depends(_require_admin),
):
    frame, total = get_recent_audit_events(limit=limit, offset=offset)
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="audit_log",
        detail=f"limit={limit}, offset={offset}",
    )
    items = [
        AuditLogRecordModel.model_validate(record).model_dump(mode="json")
        for record in frame.fillna("").to_dict(orient="records")
    ]
    return _response_envelope(items, limit=limit, offset=offset, total=total)


@app.get("/api/v1/workers")
@limiter.limit(_rate_limit)
def list_workers(request: Request, _: str = Depends(_require_admin)):
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="worker_state",
        detail="worker state requested",
    )
    frame = get_worker_state()
    items = [
        WorkerHeartbeatModel.model_validate(
            {
                **record,
                "metadata": {} if not record.get("metadata") else record["metadata"],
            }
        ).model_dump(mode="json")
        for record in frame.fillna("").to_dict(orient="records")
    ]
    return {"items": items, "count": len(items)}


@app.get("/api/v1/narratives")
@limiter.limit(_rate_limit)
def list_narratives(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    _: str = Depends(_authorized_role),
):
    frame, total = list_generated_narratives(limit=limit, offset=offset)
    items = [
        NarrativeRecordModel.model_validate(record).model_dump(mode="json")
        for record in frame.fillna("").to_dict(orient="records")
    ]
    return _response_envelope(items, limit=limit, offset=offset, total=total)


@app.get("/api/ui/command/summary")
@limiter.limit(_rate_limit)
def get_ui_command_summary(
    request: Request,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_command_summary

    return _data_envelope(get_command_summary())


@app.get("/api/ui/deployments/{deployment_id}")
@limiter.limit(_rate_limit)
def get_ui_deployment_detail(
    request: Request,
    deployment_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_deployment_detail

    try:
        return _data_envelope(get_deployment_detail(deployment_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/campaigns")
@limiter.limit(_rate_limit)
def get_ui_campaigns(
    request: Request,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_campaigns_ui

    return _data_envelope(get_campaigns_ui())


@app.get("/api/ui/campaigns/{campaign_id}")
@limiter.limit(_rate_limit)
def get_ui_campaign_detail(
    request: Request,
    campaign_id: str,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_campaign_detail

    try:
        return _data_envelope(get_campaign_detail(campaign_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/brief")
@limiter.limit(_rate_limit)
def get_ui_narrative_brief(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_brief_for_narrative

    try:
        return _data_envelope(get_brief_for_narrative(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives")
@limiter.limit(_rate_limit)
def get_ui_narratives_list(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    risk: str | None = None,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narratives_list

    return _data_envelope(get_narratives_list(limit=limit, offset=offset, risk_filter=risk))


@app.get("/api/ui/narratives/{narrative_id}/nti")
@limiter.limit(_rate_limit)
def get_ui_narrative_nti(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_nti_detail

    return _data_envelope(get_nti_detail(narrative_id))


@app.get("/api/ui/narratives/{narrative_id}/workspace")
@limiter.limit(_rate_limit)
def get_ui_narrative_workspace(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_workspace

    try:
        return _data_envelope(get_narrative_workspace(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/investigation")
@limiter.limit(_rate_limit)
def get_ui_narrative_investigation(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_investigation

    try:
        return _data_envelope(get_narrative_investigation(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/respond")
@limiter.limit(_rate_limit)
def get_ui_narrative_respond(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_respond

    try:
        return _data_envelope(get_narrative_respond(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/outcomes")
@limiter.limit(_rate_limit)
def get_ui_narrative_outcomes(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_outcomes

    try:
        return _data_envelope(get_narrative_outcomes(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/graph")
@limiter.limit(_rate_limit)
def get_ui_narrative_graph(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_graph

    try:
        return _data_envelope(get_narrative_graph(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/map")
@limiter.limit(_rate_limit)
def get_ui_narrative_map(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_map

    try:
        return _data_envelope(get_narrative_map(narrative_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/narratives/{narrative_id}/case-history")
@limiter.limit(_rate_limit)
def get_ui_narrative_case_history(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_narrative_case_history

    return _data_envelope(get_narrative_case_history(narrative_id))


@app.get("/api/ui/system/summary")
@limiter.limit(_rate_limit)
def get_ui_system_summary(
    request: Request,
    _: str = Depends(_authorized_role),
):
    from app.services.ui_gateway import get_system_summary

    return _data_envelope(get_system_summary())


@app.get("/api/ui/admin/tenant-summary")
@limiter.limit(_rate_limit)
def get_ui_admin_tenant_summary(
    request: Request,
    _: str = Depends(_require_admin),
):
    from app.services.ui_gateway import get_admin_tenant_summary

    return _data_envelope(get_admin_tenant_summary())


@app.get("/api/v1/narratives/{narrative_id}/annotations")
@limiter.limit(_rate_limit)
def list_narrative_annotations(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.investigation_workspace import list_annotations

    return _data_envelope({"annotations": list_annotations(narrative_id)})


@app.post("/api/v1/narratives/{narrative_id}/annotations")
@limiter.limit(_rate_limit)
def create_narrative_annotation(
    request: Request,
    narrative_id: int,
    body: NarrativeAnnotationRequest,
    _: str = Depends(_authorized_role),
):
    from app.services.investigation_workspace import add_annotation

    return _data_envelope(add_annotation(narrative_id, body.analyst_id, body.note))


@app.get("/api/v1/narratives/{narrative_id}/snapshots")
@limiter.limit(_rate_limit)
def list_investigation_snapshots(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.investigation_workspace import list_snapshots

    return _data_envelope({"snapshots": list_snapshots(narrative_id)})


@app.post("/api/v1/narratives/{narrative_id}/snapshots")
@limiter.limit(_rate_limit)
def create_investigation_snapshot(
    request: Request,
    narrative_id: int,
    body: InvestigationSnapshotRequest,
    _: str = Depends(_authorized_role),
):
    from app.services.investigation_workspace import create_snapshot

    return _data_envelope(create_snapshot(narrative_id, body.analyst_id, body.title))


@app.get("/api/v1/narratives/{narrative_id}/evidence-pack")
@limiter.limit(_rate_limit)
def get_narrative_evidence_pack(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.investigation_workspace import build_evidence_pack

    return _data_envelope(build_evidence_pack(narrative_id))


@app.get("/api/v1/narratives/{narrative_id}/research-pack")
@limiter.limit(_rate_limit)
def get_narrative_research_pack(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.research_pack_builder import build_research_pack

    return _data_envelope(build_research_pack(narrative_id))


@app.get("/api/v1/narratives/{narrative_id}/response-runs")
@limiter.limit(_rate_limit)
def get_narrative_response_runs(
    request: Request,
    narrative_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    _: str = Depends(_authorized_role),
):
    from app.services.response_runs import list_response_runs

    runs = list_response_runs(narrative_id, limit=limit)
    return _response_envelope(runs, limit=limit, offset=0, total=len(runs))


@app.get("/api/v1/response-runs/contracts")
@limiter.limit(_rate_limit)
def get_response_run_contracts(
    request: Request,
    _: str = Depends(_authorized_role),
):
    from app.services.response_runs import get_response_stage_registry

    return _data_envelope(get_response_stage_registry())


@app.post("/api/v1/narratives/{narrative_id}/response-runs")
@limiter.limit(_rate_limit)
def create_narrative_response_run(
    request: Request,
    narrative_id: int,
    body: ResponseRunCreateRequest = Body(default_factory=ResponseRunCreateRequest),
    _: str = Depends(_authorized_role),
):
    from app.services.response_runs import create_response_run

    return _data_envelope(
        create_response_run(
            narrative_id,
            initiated_by=body.initiated_by,
            strategy_id=body.strategy_id,
            mission_type=body.mission_type,
            context=body.context,
        )
    )


@app.get("/api/v1/response-runs/{run_id}")
@limiter.limit(_rate_limit)
def get_response_run_detail(
    request: Request,
    run_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.response_runs import get_response_run

    return _data_envelope(get_response_run(run_id))


@app.post("/api/v1/response-runs/{run_id}/stages")
@limiter.limit(_rate_limit)
def create_response_run_stage_event(
    request: Request,
    run_id: int,
    body: ResponseRunStageRequest,
    _: str = Depends(_authorized_role),
):
    from app.services.response_runs import create_response_run_stage, ResponseRunPolicyError

    try:
        return _data_envelope(
            create_response_run_stage(
                run_id,
                stage_name=body.stage_name,
                stage_status=body.stage_status,
                actor_id=body.actor_id,
                stage_order=body.stage_order,
                attempt_number=body.attempt_number,
                input_payload=body.input_payload,
                output_payload=body.output_payload,
                evaluation=body.evaluation,
                diagnosis=body.diagnosis,
            )
        )
    except ResponseRunPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/response-runs/{run_id}/rewrite/{stage_name}")
@limiter.limit(_rate_limit)
def request_response_run_rewrite(
    request: Request,
    run_id: int,
    stage_name: str,
    body: ResponseRunRewriteRequest = Body(default_factory=ResponseRunRewriteRequest),
    _: str = Depends(_authorized_role),
):
    from app.services.response_runs import (
        request_stage_rewrite,
        ResponseRunPolicyError,
        ResponseRunRewriteError,
    )

    try:
        return _data_envelope(
            request_stage_rewrite(
                run_id,
                stage_name=stage_name,
                requested_by=body.requested_by,
                reason_codes=body.reason_codes,
                instruction=body.instruction,
            )
        )
    except ResponseRunRewriteError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ResponseRunPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/v1/response-runs/{run_id}/components")
@limiter.limit(_rate_limit)
def get_response_run_components(
    request: Request,
    run_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import list_response_components

    return _data_envelope({"components": list_response_components(run_id)})


@app.post("/api/v1/response-runs/{run_id}/components")
@limiter.limit(_rate_limit)
def create_response_run_component(
    request: Request,
    run_id: int,
    body: ResponseComponentRequest,
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import create_response_component, ResponseComponentError

    try:
        return _data_envelope(
            create_response_component(
                run_id,
                stage_name=body.stage_name,
                component_type=body.component_type,
                component_key=body.component_key,
                content=body.content,
                created_by=body.created_by,
                source_stage_id=body.source_stage_id,
                score=body.score,
                failure_reasons=body.failure_reasons,
            )
        )
    except ResponseComponentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/response-runs/{run_id}/components/{component_id}/rewrite")
@limiter.limit(_rate_limit)
def rewrite_response_run_component(
    request: Request,
    run_id: int,
    component_id: int,
    body: ResponseComponentRewriteRequest,
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import (
        get_response_component,
        rewrite_response_component,
        ResponseComponentError,
    )

    try:
        component = get_response_component(component_id)
        if not component or int(component.get("run_id") or 0) != run_id:
            raise ResponseComponentError("component_id does not belong to the specified run")
        return _data_envelope(
            rewrite_response_component(
                component_id,
                rewritten_by=body.rewritten_by,
                updated_content=body.updated_content,
                reason_codes=body.reason_codes,
                instruction=body.instruction,
            )
        )
    except ResponseComponentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/response-runs/{run_id}/assemble")
@limiter.limit(_rate_limit)
def assemble_response_run_components(
    request: Request,
    run_id: int,
    body: ResponseAssembleRequest = Body(default_factory=ResponseAssembleRequest),
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import assemble_response_components, ResponseComponentError

    try:
        return _data_envelope(
            assemble_response_components(
                run_id,
                assembled_by=body.assembled_by,
                format_type=body.format_type,
            )
        )
    except ResponseComponentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/response-runs/{run_id}/materialize-final")
@limiter.limit(_rate_limit)
def materialize_response_run_final_asset(
    request: Request,
    run_id: int,
    body: ResponseAssembleRequest = Body(default_factory=ResponseAssembleRequest),
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import materialize_final_asset, ResponseComponentError

    try:
        return _data_envelope(
            materialize_final_asset(
                run_id,
                materialized_by=body.assembled_by,
                format_type=body.format_type,
            )
        )
    except ResponseComponentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/response-runs/{run_id}/components/synthesize")
@limiter.limit(_rate_limit)
def synthesize_response_run_components(
    request: Request,
    run_id: int,
    body: ResponseAssembleRequest = Body(default_factory=ResponseAssembleRequest),
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import synthesize_components_from_run, ResponseComponentError

    try:
        return _data_envelope(
            {
                "components": synthesize_components_from_run(
                    run_id,
                    created_by=body.assembled_by,
                )
            }
        )
    except ResponseComponentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/v1/response-runs/{run_id}/build-trace")
@limiter.limit(_rate_limit)
def get_response_run_build_trace(
    request: Request,
    run_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.response_components import export_response_build_trace, ResponseComponentError

    try:
        return _data_envelope(export_response_build_trace(run_id))
    except ResponseComponentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/v1/narratives/{narrative_id}/response-learnings")
@limiter.limit(_rate_limit)
def get_narrative_response_learnings_endpoint(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.response_learning import get_narrative_response_learnings

    return _data_envelope(get_narrative_response_learnings(narrative_id))


@app.get("/api/v1/strategies/{strategy_id}/effectiveness-profile")
@limiter.limit(_rate_limit)
def get_strategy_effectiveness_profile_endpoint(
    request: Request,
    strategy_id: str,
    _: str = Depends(_authorized_role),
):
    from app.services.response_learning import get_strategy_effectiveness_profile

    return _data_envelope(get_strategy_effectiveness_profile(strategy_id))


@app.get("/api/v1/responses")
@limiter.limit(_rate_limit)
def list_responses(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    _: str = Depends(_authorized_role),
):
    frame, total = list_generated_responses(limit=limit, offset=offset)
    items = [
        ResponseRecordModel.model_validate(record).model_dump(mode="json")
        for record in frame.fillna("").to_dict(orient="records")
    ]
    return _response_envelope(items, limit=limit, offset=offset, total=total)


@app.get("/api/v1/deployments")
@limiter.limit(_rate_limit)
def list_deployments(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    _: str = Depends(_authorized_role),
):
    frame, total = list_response_deployments(limit=limit, offset=offset)
    items = [
        DeploymentRecordModel.model_validate(record).model_dump(mode="json")
        for record in frame.fillna("").to_dict(orient="records")
    ]
    return _response_envelope(items, limit=limit, offset=offset, total=total)


@app.post("/api/v1/admin/pipeline/trigger")
async def admin_trigger_pipeline(_: str = Depends(_require_admin)):
    """Trigger a full ingestion + narrative pipeline run asynchronously."""
    result = await run_ingestion_async()
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="pipeline_trigger",
        detail=f"sources={result.get('total_sources', 0)} success={result.get('successful_sources', 0)}",
    )
    return AdminActionResponse(
        action="trigger_pipeline",
        status="success",
        detail="Ingestion pipeline triggered",
        metadata=result,
    ).model_dump(mode="json")


@app.post("/api/v1/admin/queues/clear")
def clear_queues(
    request: AdminQueueClearRequest = Body(default=AdminQueueClearRequest()),
    _: str = Depends(_require_admin),
):
    queue_provider = get_queue_provider()
    queue_provider.clear()
    detail = "All queues cleared" if not request.queue_name else f"Cleared configured queues; requested queue={request.queue_name}"
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="queue_clear",
        detail=detail,
    )
    return AdminActionResponse(
        action="clear_queues",
        status="success",
        detail=detail,
        metadata={"queue_backend": get_settings().queue_backend},
    ).model_dump(mode="json")


@app.post("/api/v1/admin/workers/{worker_name}/release")
def release_worker(worker_name: str, _: str = Depends(_require_admin)):
    result = get_queue_provider().release_worker(worker_name)
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success" if result.get("released", False) else "denied",
        resource="worker_release",
        detail=worker_name,
    )
    return AdminActionResponse(
        action="release_worker",
        status="success" if result.get("released", False) else "denied",
        detail=f"Worker lease release requested for {worker_name}",
        metadata=result,
    ).model_dump(mode="json")


@app.post("/api/v1/admin/alerts/publish")
def admin_publish_alerts(_: str = Depends(_require_admin)):
    result = publish_alerts()
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="alerts_publish",
        detail=f"delivered={result.get('delivered', 0)}",
    )
    return AdminActionResponse(
        action="publish_alerts",
        status="success",
        detail="Alert publish requested",
        metadata=result,
    ).model_dump(mode="json")


@app.post("/api/v1/admin/metrics/export")
def admin_export_metrics(_: str = Depends(_require_admin)):
    output_path = write_monitoring_snapshot()
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="metrics_export",
        detail=output_path,
    )
    return AdminActionResponse(
        action="export_metrics",
        status="success",
        detail="Monitoring snapshot exported",
        metadata={"output_path": output_path},
    ).model_dump(mode="json")


@app.post("/api/v1/admin/responses/generate")
def admin_generate_response(
    request: GenerateResponseRequest,
    _: str = Depends(_require_admin),
):
    response_text = generate_response(request.label, request.posts)
    narrative_id = create_narrative_record(
        label=request.label,
        posts=request.posts,
        actors=request.actors,
        risk_level=request.risk_level,
        velocity=None,
    )
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text=response_text,
        status="generated",
    )
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="response_generate",
        detail=f"narrative_id={narrative_id}, response_id={response_id}",
    )
    return AdminActionResponse(
        action="generate_response",
        status="success",
        detail="Response generated and stored",
        metadata={
            "narrative_id": narrative_id,
            "response_id": response_id,
        },
    ).model_dump(mode="json")


@app.post("/api/v1/admin/deployments/create")
def admin_create_deployment(
    request: DeployResponseRequest,
    _: str = Depends(_require_admin),
):
    response_frame, _ = list_generated_responses(limit=500, offset=0)
    matching = response_frame[response_frame["id"] == request.response_id]
    response_text = matching.iloc[0]["response_text"] if not matching.empty else "Response unavailable"
    deploy_response(
        f"narrative:{request.narrative_id}",
        response_text,
        narrative_id=request.narrative_id,
        response_id=request.response_id,
        channel=request.channel,
    )
    audit_auth_attempt(
        actor_type="api",
        actor_id="admin",
        role="admin",
        status="success",
        resource="deployment_create",
        detail=f"narrative_id={request.narrative_id}, response_id={request.response_id}",
    )
    return AdminActionResponse(
        action="create_deployment",
        status="success",
        detail="Deployment recorded",
        metadata={
            "narrative_id": request.narrative_id,
            "response_id": request.response_id,
            "channel": request.channel,
        },
    ).model_dump(mode="json")


# ── Source health & reliability endpoints ─────────────────────────────────────

@app.get("/api/v1/sources/health")
@limiter.limit(_rate_limit)
def sources_health(
    request: Request,
    _: str = Depends(_authorized_role),
):
    """Circuit breaker state + reliability tier for every active source."""
    breakers = all_breaker_states()          # {source: {state, failures, ...}}
    reliability = {r["source"]: r for r in get_all_reliability(limit=100)}

    combined = {}
    all_keys = set(breakers) | set(reliability)
    for src in all_keys:
        combined[src] = {
            "circuit_breaker": breakers.get(src, {"state": "UNKNOWN"}),
            "reliability": reliability.get(src, {"reliability_tier": "UNKNOWN", "reliability_score": None}),
        }

    return combined


@app.get("/api/v1/sources/reliability")
@limiter.limit(_rate_limit)
def sources_reliability(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    _: str = Depends(_authorized_role),
):
    """Per-source reliability scores ordered by score descending."""
    results = get_all_reliability(limit=limit)
    return _response_envelope(results, limit=limit, offset=0, total=len(results))


# ── CIB (Coordinated Inauthentic Behavior) endpoints ─────────────────────────

@app.get("/api/v1/cib/flagged")
@limiter.limit(_rate_limit)
def cib_flagged(
    request: Request,
    min_score: float = Query(default=0.3, ge=0.0, le=1.0),
    limit: int = Query(default=50, ge=1, le=200),
    _: str = Depends(_authorized_role),
):
    """Return events currently flagged as coordinated inauthentic behavior."""
    results = get_cib_flagged_events(limit=limit, min_score=min_score)
    return _response_envelope(results, limit=limit, offset=0, total=len(results))


@app.post("/api/v1/admin/cib/scan")
@limiter.limit(_rate_limit)
def cib_scan(
    request: Request,
    hours_back: int = Query(default=6, ge=1, le=72),
    _: str = Depends(_require_admin),
):
    """Trigger an on-demand CIB scan over recent events."""
    result = run_cib_scan(hours_back=hours_back)
    return AdminActionResponse(
        action="cib_scan",
        status="success",
        detail=f"CIB scan complete — scanned {result.get('scanned', 0)} events",
        metadata=result,
    ).model_dump(mode="json")


# ── Webhook push-ingest endpoint ──────────────────────────────────────────────

@app.post("/api/v1/ingest/webhook/{source}")
@limiter.limit(_rate_limit)
def webhook_ingest(
    request: Request,
    source: str,
    payload: WebhookEventRequest,
    _: str = Depends(_require_admin),
):
    """Accept a push payload from an external source and enqueue it directly.

    Payload format:
        {
            "title": "...",
            "content": "...",          (required)
            "url": "...",
            "author": "...",
            "platform": "...",
            "created_at": "2026-03-18T10:00:00Z"   (optional, defaults to now)
        }
    """
    import json as _json
    from datetime import datetime, timezone
    from app.services.queue_provider import get_queue_provider
    from app.services.normalizer import normalize_event

    now_iso = datetime.now(timezone.utc).isoformat()
    event = {
        "source": source,
        "platform": payload.platform or source,
        "title": payload.title,
        "content": payload.content,
        "url": payload.url,
        "author": payload.author,
        "created_at": payload.created_at or now_iso,
        "lineage": _json.dumps(
            {"source": source, "collected_at": now_iso, "via": "webhook"},
            separators=(",", ":"),
        ),
    }
    try:
        normalized = normalize_event(
            platform=event["platform"],
            source=event["source"],
            author=event.get("author"),
            content=event["content"],
            url=event.get("url"),
            created_at=event["created_at"],
            title=event.get("title"),
        )
        queue = get_queue_provider()
        queue.publish("raw", _json.dumps(normalized))
        audit_auth_attempt(
            actor_type="api",
            actor_id="admin",
            role="admin",
            status="success",
            resource=f"ingest/webhook/{source}",
            detail=f"Enqueued 1 event from {source}",
        )
        return AdminActionResponse(
            action="webhook_ingest",
            status="success",
            detail=f"Event from {source!r} enqueued",
            metadata={"source": source, "queued_at": now_iso},
        ).model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ── Narrative Threat Index (NTI) endpoints ────────────────────────────────────

_rate_limit = getattr(_settings, "api_rate_limit", "60/minute")


@app.get("/api/v1/nti/{narrative_id}")
@limiter.limit(_rate_limit)
def nti_get_score(
    request: Request,
    narrative_id: str,
    _: str = Depends(_authorized_role),
):
    """Return the most recent NTI score for a narrative, with full driver breakdown."""
    score = get_nti_score(narrative_id)
    if score is None:
        raise HTTPException(status_code=404, detail=f"No NTI score found for narrative {narrative_id!r}")
    return score


@app.get("/api/v1/nti/scores/list")
@limiter.limit(_rate_limit)
def nti_list_scores(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    min_tier: str = Query(default=None),
    _: str = Depends(_authorized_role),
):
    """List recent NTI scores across all narratives.

    Filter by min_tier: LOW, MEDIUM, HIGH, or CRITICAL.
    """
    scores = list_nti_scores(limit=limit, min_tier=min_tier)
    return NTIScoreListResponse(scores=scores, count=len(scores)).model_dump(mode="json")


@app.get("/api/v1/nti/weights")
@limiter.limit(_rate_limit)
def nti_get_weights(
    request: Request,
    _: str = Depends(_authorized_role),
):
    """Return the currently active NTI weight set and all saved weight sets."""
    active_weights, active_name = get_active_weights()
    all_sets = list_weight_sets()
    return NTIWeightsResponse(
        active={"name": active_name, "weights": active_weights},
        all_sets=all_sets,
    ).model_dump(mode="json")


@app.post("/api/v1/admin/nti/weights")
@limiter.limit(_rate_limit)
def nti_save_weights(
    request: Request,
    payload: dict = Body(...),
    _: str = Depends(_require_admin),
):
    """Save a new named weight set.

    Payload:
        {
            "name": "calibrated_v2",
            "weights": {"cib": 0.35, "velocity": 0.25, ...},
            "notes": "Increased CIB weight after Q1 feedback",
            "activate": true
        }
    """
    name     = payload.get("name")
    weights  = payload.get("weights")
    notes    = payload.get("notes", "")
    activate = bool(payload.get("activate", False))

    if not name or not weights:
        raise HTTPException(status_code=422, detail="'name' and 'weights' are required")

    ok = save_weight_set(name, weights, notes=notes, activate=activate)
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to save weight set")

    return AdminActionResponse(
        action="nti_save_weights",
        status="success",
        detail=f"Weight set '{name}' saved" + (" and activated" if activate else ""),
        metadata={"name": name, "weights": weights, "activated": activate},
    ).model_dump(mode="json")


@app.post("/api/v1/admin/nti/weights/{name}/activate")
@limiter.limit(_rate_limit)
def nti_activate_weights(
    request: Request,
    name: str,
    _: str = Depends(_require_admin),
):
    """Activate a saved weight set by name."""
    ok = activate_weight_set(name)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Weight set '{name}' not found or activation failed")
    return AdminActionResponse(
        action="nti_activate_weights",
        status="success",
        detail=f"Weight set '{name}' is now active",
        metadata={"activated": name},
    ).model_dump(mode="json")


@app.post("/api/v1/nti/feedback")
@limiter.limit(_rate_limit)
def nti_submit_feedback(
    request: Request,
    payload: dict = Body(...),
    _: str = Depends(_authorized_role),
):
    """Submit analyst feedback on an NTI score.

    Payload:
        {
            "narrative_id": "42",
            "override_tier": "HIGH",
            "reason": "Missed the coordinated Telegram push — should be HIGH",
            "analyst_id": "analyst_01"   (optional)
        }
    """
    narrative_id  = payload.get("narrative_id")
    override_tier = payload.get("override_tier")
    reason        = payload.get("reason", "")
    analyst_id    = payload.get("analyst_id", "analyst")

    if not narrative_id or not override_tier:
        raise HTTPException(status_code=422, detail="'narrative_id' and 'override_tier' are required")
    if override_tier.upper() not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
        raise HTTPException(status_code=422, detail="override_tier must be LOW/MEDIUM/HIGH/CRITICAL")

    ok = record_analyst_feedback(
        narrative_id=narrative_id,
        override_tier=override_tier,
        reason=reason,
        analyst_id=analyst_id,
    )
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to record feedback")

    return NTIFeedbackResponse(
        status="recorded",
        narrative_id=narrative_id,
        override_tier=override_tier.upper(),
    ).model_dump(mode="json")


@app.get("/api/v1/nti/calibration")
@limiter.limit(_rate_limit)
def nti_calibration_status(
    request: Request,
    _: str = Depends(_require_admin),
):
    """Return analyst feedback summary and suggested weight adjustments."""
    return NTICalibrationResponse(
        feedback_summary=get_feedback_summary(),
        weight_suggestions=suggest_weight_adjustments(),
    ).model_dump(mode="json")


# ── Campaign Attribution endpoints ────────────────────────────────────────────

@app.get("/api/v1/campaigns")
@limiter.limit(_rate_limit)
def campaigns_list(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    _: str = Depends(_authorized_role),
):
    """Return active and emerging narrative campaigns with attribution."""
    from app.intelligence.narrative_campaigns import get_campaign_threat_summary
    return get_campaign_threat_summary()


@app.post("/api/v1/admin/campaigns/detect")
@limiter.limit(_rate_limit)
def campaigns_detect(
    request: Request,
    days_back: int = Query(default=30, ge=1, le=90),
    _: str = Depends(_require_admin),
):
    """Trigger an on-demand campaign detection cycle."""
    from app.intelligence.narrative_campaigns import run_campaign_analysis
    result = run_campaign_analysis(days_back=days_back)
    return AdminActionResponse(
        action="campaign_detection",
        status="success",
        detail=f"Detected {result.get('campaigns_detected', 0)} campaigns from {result.get('narratives_analyzed', 0)} narratives",
        metadata=result,
    ).model_dump(mode="json")


@app.get("/api/v1/campaigns/actor-network")
@limiter.limit(_rate_limit)
def campaigns_actor_network(
    request: Request,
    _: str = Depends(_authorized_role),
):
    """Return actor influence scores and community clusters across active campaigns."""
    from app.intelligence.narrative_campaigns import get_campaign_threat_summary
    from app.intelligence.narrative_actor_graph import summarize_actor_network

    campaigns = get_campaign_threat_summary().get("campaigns", [])
    actor_lists = [c.get("top_actors", []) for c in campaigns if c.get("top_actors")]
    if not actor_lists:
        return {"top_actors": [], "communities": [], "node_count": 0, "edge_count": 0}
    return summarize_actor_network(actor_lists)


@app.post("/api/v1/admin/nti/replay")
@limiter.limit(_rate_limit)
def nti_replay_scores(
    request: Request,
    payload: dict = Body(...),
    _: str = Depends(_require_admin),
):
    """Re-score historical narratives with a given weight set.

    Use this after saving a new weight set to see what your last N narratives
    would have scored under the new weights — without changing live scores.

    Payload:
        {
            "weight_set_name": "calibrated_v2",
            "limit": 100
        }
    """
    from app.services.nti_calibration import replay_scores

    name  = payload.get("weight_set_name")
    limit = int(payload.get("limit", 100))

    if not name:
        raise HTTPException(status_code=422, detail="'weight_set_name' is required")

    result = replay_scores(weight_set_name=name, limit=min(limit, 500))
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])

    return AdminActionResponse(
        action="nti_replay",
        status="success",
        detail=result.get("interpretation", "Replay complete"),
        metadata=result,
    ).model_dump(mode="json")


# ── Ontology endpoints ────────────────────────────────────────────────────────

def _ont_cursor():
    """Context manager: yields an active DB cursor for ontology queries."""
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    finally:
        return_connection(conn)


@app.get("/api/v1/actors")
@limiter.limit(_rate_limit)
def actors_list(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    actor_type: str = Query(default=None),
    min_risk: float = Query(default=0.0, ge=0.0, le=1.0),
    order_by: str = Query(default="risk_score"),
    _: str = Depends(_authorized_role),
):
    """List actor objects from the ontology, ordered by risk or recency.

    actor_type: PERSON, ORG, STATE, MEDIA, ACCOUNT
    order_by:   risk_score (default) | last_seen
    """
    from app.ontology.entity_resolver import list_actors
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            actors = list_actors(
                cur,
                limit=limit,
                actor_type=actor_type,
                min_risk=min_risk,
                order_by=order_by,
            )
        conn.commit()
    finally:
        return_connection(conn)
    return {"actors": actors, "count": len(actors)}


@app.get("/api/v1/actors/{actor_id}")
@limiter.limit(_rate_limit)
def actor_detail(
    request: Request,
    actor_id: str,
    _: str = Depends(_authorized_role),
):
    """Return a single actor object with full metadata."""
    from app.ontology.entity_resolver import get_actor
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            actor = get_actor(actor_id, cur)
        conn.commit()
    finally:
        return_connection(conn)
    if actor is None:
        raise HTTPException(status_code=404, detail=f"Actor {actor_id!r} not found")
    return actor


@app.get("/api/v1/actors/{actor_id}/network")
@limiter.limit(_rate_limit)
def actor_network(
    request: Request,
    actor_id: str,
    hops: int = Query(default=1, ge=1, le=2),
    rel_types: str = Query(default=None, description="Comma-separated relationship types"),
    _: str = Depends(_authorized_role),
):
    """Return the ego graph (N hops) around an actor.

    Returns all nodes and edges within hops of the given actor.
    hops=1 → direct connections only (fast)
    hops=2 → connections-of-connections (deeper, slower)
    """
    from app.ontology.graph import get_ego_graph
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            types = [t.strip().upper() for t in rel_types.split(",")] if rel_types else None
            graph = get_ego_graph(cur, actor_id, hops=hops, rel_types=types)
        conn.commit()
    finally:
        return_connection(conn)
    if graph["node_count"] == 0:
        raise HTTPException(status_code=404, detail=f"Actor {actor_id!r} not found in ontology")
    return graph


@app.get("/api/v1/ontology/graph")
@limiter.limit(_rate_limit)
def ontology_full_graph(
    request: Request,
    limit: int = Query(default=200, ge=10, le=500),
    _: str = Depends(_authorized_role),
):
    """Export the full ontology graph (nodes + edges) for visualization.

    Capped at limit nodes (highest-risk actors + highest-NTI narratives).
    Returns Plotly/D3-compatible node+edge lists.
    """
    from app.ontology.graph import export_full_graph
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            graph = export_full_graph(cur, limit_nodes=limit)
        conn.commit()
    finally:
        return_connection(conn)
    return graph


@app.get("/api/v1/ontology/stats")
@limiter.limit(_rate_limit)
def ontology_stats(
    request: Request,
    _: str = Depends(_authorized_role),
):
    """Return high-level ontology graph statistics."""
    from app.ontology.graph import get_graph_stats
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            stats = get_graph_stats(cur)
        conn.commit()
    finally:
        return_connection(conn)
    return stats


# ── Phase 6 — Ontology Search + Phase 4/5/7 graph queries ───────────────────

@app.get("/api/v1/ontology/search")
@limiter.limit(_rate_limit)
def ontology_search(
    request: Request,
    q: str = Query(..., min_length=2, description="Natural language search query"),
    top_k: int = Query(20, ge=1, le=100),
    platform: Optional[str] = Query(None, description="Filter: only narratives on this platform"),
    risk_level: Optional[str] = Query(None, description="Filter: LOW / MEDIUM / HIGH / CRITICAL"),
    min_nti: Optional[float] = Query(None, description="Filter: minimum NTI score"),
    psych_vector: Optional[str] = Query(None, description="Filter: emotion this narrative EVOKES"),
    _: str = Depends(_authorized_role),
):
    """Semantic + hybrid ontology search.

    Embeds the query and finds semantically similar narratives.
    Optional graph filters (platform, risk_level, min_nti, psych_vector)
    narrow results using ontology relationships.

    Returns narratives with similarity_score, NTI, platform list, and emotion vectors.
    """
    from app.ontology.semantic_query import hybrid_search, search_narratives_semantic
    from app.storage.db_provider import connect, return_connection

    filters = {}
    if platform:
        filters["platform"] = platform
    if risk_level:
        filters["risk_level"] = risk_level.upper()
    if min_nti is not None:
        filters["min_nti"] = min_nti
    if psych_vector:
        filters["psych_vector"] = psych_vector.upper()

    conn = connect()
    try:
        with conn.cursor() as cur:
            if filters:
                results = hybrid_search(cur, q, filters=filters, top_k=top_k)
            else:
                results = search_narratives_semantic(cur, q, top_k=top_k)
        conn.commit()
    finally:
        return_connection(conn)

    return ApiEnvelope(data={"query": q, "results": results, "count": len(results)}).model_dump(mode="json")


@app.get("/api/v1/ontology/emerging")
@limiter.limit(_rate_limit)
def ontology_emerging_narratives(
    request: Request,
    hours: int = Query(24, ge=1, le=168, description="Look-back window in hours"),
    min_nti: float = Query(0.0, ge=0.0, le=100.0),
    limit: int = Query(20, ge=1, le=100),
    _: str = Depends(_authorized_role),
):
    """Return narratives with new activity in the last N hours.

    Detects emergence via new SPREADS_ON and AMPLIFIES edges.
    Useful for real-time threat monitoring.
    """
    from app.ontology.semantic_query import get_emerging_narratives
    from app.storage.db_provider import connect, return_connection

    conn = connect()
    try:
        with conn.cursor() as cur:
            results = get_emerging_narratives(cur, hours=hours, min_nti=min_nti, limit=limit)
        conn.commit()
    finally:
        return_connection(conn)

    return ApiEnvelope(data={"results": results, "count": len(results), "window_hours": hours}).model_dump(mode="json")


@app.get("/api/v1/ontology/narratives/{narrative_id}/emotions")
@limiter.limit(_rate_limit)
def narrative_emotions(
    request: Request,
    narrative_id: str,
    _: str = Depends(_authorized_role),
):
    """Return psychological emotion vectors a narrative EVOKES (Phase 4)."""
    from app.ontology.graph import get_narrative_emotions
    from app.storage.db_provider import connect, return_connection

    conn = connect()
    try:
        with conn.cursor() as cur:
            emotions = get_narrative_emotions(cur, narrative_id)
        conn.commit()
    finally:
        return_connection(conn)

    return ApiEnvelope(data={"narrative_id": narrative_id, "emotions": emotions}).model_dump(mode="json")


@app.get("/api/v1/ontology/narratives/{narrative_id}/actions")
@limiter.limit(_rate_limit)
def narrative_actions(
    request: Request,
    narrative_id: str,
    limit: int = Query(50, ge=1, le=200),
    _: str = Depends(_authorized_role),
):
    """Return all actions deployed against a narrative (Phase 5)."""
    from app.ontology.graph import get_narrative_actions
    from app.storage.db_provider import connect, return_connection

    conn = connect()
    try:
        with conn.cursor() as cur:
            actions = get_narrative_actions(cur, narrative_id, limit=limit)
        conn.commit()
    finally:
        return_connection(conn)

    return ApiEnvelope(data={"narrative_id": narrative_id, "actions": actions, "count": len(actions)}).model_dump(mode="json")


@app.get("/api/v1/ontology/narratives/{narrative_id}/triggers")
@limiter.limit(_rate_limit)
def narrative_triggers(
    request: Request,
    narrative_id: str,
    _: str = Depends(_authorized_role),
):
    """Return real-world events that may have triggered a narrative (Phase 7)."""
    from app.ontology.graph import get_narrative_triggers
    from app.storage.db_provider import connect, return_connection

    conn = connect()
    try:
        with conn.cursor() as cur:
            triggers = get_narrative_triggers(cur, narrative_id)
        conn.commit()
    finally:
        return_connection(conn)

    return ApiEnvelope(data={"narrative_id": narrative_id, "triggers": triggers}).model_dump(mode="json")


@app.get("/api/v1/ontology/effectiveness")
@limiter.limit(_rate_limit)
def action_effectiveness(
    request: Request,
    days: int = Query(30, ge=1, le=365),
    _: str = Depends(_authorized_role),
):
    """Return action effectiveness statistics across all deployed counter-narratives (Phase 5)."""
    from app.ontology.graph import get_action_effectiveness
    from app.storage.db_provider import connect, return_connection

    conn = connect()
    try:
        with conn.cursor() as cur:
            stats = get_action_effectiveness(cur, days=days)
        conn.commit()
    finally:
        return_connection(conn)

    return ApiEnvelope(data=stats).model_dump(mode="json")


# ── M2 — Analyst Briefs ──────────────────────────────────────────────────────

@app.get("/api/v1/narratives/{narrative_id}/brief")
@limiter.limit(_rate_limit)
def get_narrative_brief(
    request: Request,
    narrative_id: int,
    regenerate: bool = Query(False, description="Force regeneration even if a brief already exists"),
    _: str = Depends(_authorized_role),
):
    """Return the analyst brief for a narrative.

    The brief is a structured intelligence report that aggregates all available
    signals: NTI score, CIB analysis, actor attribution, lifecycle state,
    and recommended action.

    Set ?regenerate=true to force a fresh brief from current DB state.
    """
    from app.intelligence.analyst_brief import generate_brief, get_latest_brief
    from app.services.investigation_workspace import build_evidence_pack

    if regenerate:
        brief = generate_brief(narrative_id)
    else:
        brief = get_latest_brief(narrative_id)
        if brief is None:
            brief = generate_brief(narrative_id)

    if brief is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Narrative {narrative_id} not found",
        )
    evidence_pack = build_evidence_pack(narrative_id)
    brief = {
        **brief,
        "provenance": (evidence_pack.get("provenance") or {}),
        "evidence_pack_summary": (evidence_pack.get("summary") or {}),
    }
    return _data_envelope(brief)


@app.get("/api/v1/actor-registry")
@limiter.limit(_rate_limit)
def list_actor_registry(
    request: Request,
    min_tier: str = Query("LOW", description="Minimum risk tier: LOW, MEDIUM, HIGH, CRITICAL"),
    limit: int = Query(25, ge=1, le=100),
    _: str = Depends(_authorized_role),
):
    """List tracked actor identities from the M2 actor registry, ordered by risk score.

    This endpoint serves `actor_identities` (cross-platform persistent identity).
    For ontology-based actors see `GET /api/v1/actors`.
    """
    from app.intelligence.actor_registry import get_high_risk_actors
    import json as _json

    actors = get_high_risk_actors(min_tier=min_tier, limit=limit)
    for a in actors:
        for field in ("aliases", "platforms"):
            if isinstance(a.get(field), str):
                try:
                    a[field] = _json.loads(a[field])
                except Exception:
                    a[field] = []
    return ApiEnvelope(data={"actors": actors, "count": len(actors)}).model_dump(mode="json")


@app.get("/api/v1/actor-registry/{actor_name}/history")
@limiter.limit(_rate_limit)
def get_actor_history_endpoint(
    request: Request,
    actor_name: str,
    limit: int = Query(20, ge=1, le=100),
    _: str = Depends(_authorized_role),
):
    """Return narrative history for a named actor (cross-platform identity)."""
    from app.intelligence.actor_registry import get_actor_history, get_actor_by_name

    identity = get_actor_by_name(actor_name)
    if identity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Actor '{actor_name}' not found in registry",
        )
    history = get_actor_history(actor_name, limit=limit)
    return ApiEnvelope(data={"actor": identity, "history": history}).model_dump(mode="json")


@app.get("/api/v1/narratives/{narrative_id}/lifecycle")
@limiter.limit(_rate_limit)
def get_narrative_lifecycle(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    """Return the lifecycle transition history for a narrative."""
    from app.intelligence.narrative_lifecycle import get_lifecycle_history

    history = get_lifecycle_history(narrative_id)
    return ApiEnvelope(data={
        "narrative_id": narrative_id,
        "transitions": history,
    }).model_dump(mode="json")


@app.get("/api/v1/lifecycle/state/{state}")
@limiter.limit(_rate_limit)
def narratives_by_lifecycle_state(
    request: Request,
    state: str,
    limit: int = Query(50, ge=1, le=200),
    _: str = Depends(_authorized_role),
):
    """Return narratives currently in a given lifecycle state.

    Valid states: EMERGING, GROWING, PEAK, DECLINING, DORMANT
    """
    from app.intelligence.narrative_lifecycle import get_narratives_by_state, STATES

    if state.upper() not in STATES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid state '{state}'. Valid: {', '.join(STATES)}",
        )
    narratives = get_narratives_by_state(state.upper(), limit=limit)
    return ApiEnvelope(data={
        "state": state.upper(),
        "narratives": narratives,
        "count": len(narratives),
    }).model_dump(mode="json")


# ── M3 — Approval Queue & Deployment ─────────────────────────────────────────

@app.get("/api/v1/responses/approval-queue")
@limiter.limit(_rate_limit)
def get_approval_queue(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    risk_filter: str = Query(None, description="Filter by risk level: CRITICAL, HIGH, MEDIUM, LOW"),
    _: str = Depends(_authorized_role),
):
    """Return content formats awaiting analyst approval.

    Ordered by risk level (CRITICAL first) then quality score.
    Use this endpoint to power the analyst approval dashboard panel.
    """
    from app.services.approval_queue import get_pending_approvals, get_approval_stats
    from app.services.approval_rules import evaluate_approval_rules

    raw_items = get_pending_approvals(limit=limit, risk_filter=risk_filter)
    items = []
    for item in raw_items:
        preview = evaluate_approval_rules(
            {
                **item,
                "id": item.get("format_id"),
                "approval_status": item.get("approval_status"),
                "risk_level": item.get("risk_level"),
            },
            action="approve",
            analyst_id="analyst",
            note="",
            record_audit=False,
        )
        items.append(
            {
                **item,
                "policy_preview": preview,
                "approval_blocked": not preview.get("allow", True),
                "blocking_rule_ids": [rule.get("id") for rule in preview.get("failed_rules", [])],
                "warning_rule_ids": [rule.get("id") for rule in preview.get("warnings", [])],
            }
        )
    stats = get_approval_stats()
    return _data_envelope({
        "queue": items,
        "count": len(items),
        "stats": stats,
    })


@app.get("/api/v1/responses/{format_id}/evaluation")
@limiter.limit(_rate_limit)
def get_response_asset_evaluation(
    request: Request,
    format_id: int,
    include_model_verification: bool = Query(default=False),
    _: str = Depends(_authorized_role),
):
    from app.services.response_evaluation import evaluate_response_asset

    return _data_envelope(
        evaluate_response_asset(
            format_id,
            include_model_verification=include_model_verification,
        )
    )


@app.post("/api/v1/responses/{format_id}/approval-check")
@limiter.limit(_rate_limit)
def preview_content_format_approval(
    request: Request,
    format_id: int,
    body: ApprovalCheckRequest,
    _: str = Depends(_authorized_role),
):
    from app.services.approval_queue import get_format_by_id
    from app.services.approval_rules import evaluate_approval_rules

    record = get_format_by_id(format_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Format {format_id} not found")
    return _data_envelope(
        evaluate_approval_rules(
            record,
            action=body.action,
            analyst_id=body.analyst_id,
            note=body.note,
            record_audit=False,
        )
    )


@app.post("/api/v1/responses/{format_id}/approve")
@limiter.limit(_rate_limit)
def approve_content_format(
    request: Request,
    format_id: int,
    analyst_id: str = Body(default="analyst"),
    note: str = Body(default=""),
    expected_version: int | None = Body(default=None),
    _: str = Depends(_authorized_role),
):
    """Approve a content format for deployment.

    After approval, the format becomes eligible for deployment via
    POST /api/v1/narratives/{id}/deploy.
    """
    from app.services.approval_queue import ConcurrentEditError, approve_format
    from app.services.approval_rules import ApprovalPolicyBlockedError
    try:
        ok = approve_format(
            format_id=format_id,
            analyst_id=analyst_id,
            note=note,
            expected_version=expected_version,
        )
    except ConcurrentEditError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ApprovalPolicyBlockedError as exc:
        raise HTTPException(status_code=422, detail=exc.evaluation) from exc
    if not ok:
        raise HTTPException(status_code=404, detail=f"Format {format_id} not found")
    return _data_envelope({"format_id": format_id, "status": "APPROVED"})


@app.post("/api/v1/responses/{format_id}/reject")
@limiter.limit(_rate_limit)
def reject_content_format(
    request: Request,
    format_id: int,
    analyst_id: str = Body(default="analyst"),
    reason: str = Body(default=""),
    expected_version: int | None = Body(default=None),
    _: str = Depends(_authorized_role),
):
    """Reject a content format. It will not be deployed."""
    from app.services.approval_queue import ConcurrentEditError, reject_format
    try:
        ok = reject_format(
            format_id=format_id,
            analyst_id=analyst_id,
            reason=reason,
            expected_version=expected_version,
        )
    except ConcurrentEditError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail=f"Format {format_id} not found")
    return _data_envelope({"format_id": format_id, "status": "REJECTED"})


@app.post("/api/v1/responses/{format_id}/request-edit")
@limiter.limit(_rate_limit)
def request_content_edit(
    request: Request,
    format_id: int,
    analyst_id: str = Body(default="analyst"),
    edit_note: str = Body(default=""),
    expected_version: int | None = Body(default=None),
    _: str = Depends(_authorized_role),
):
    """Request edits to a content format before approval."""
    from app.services.approval_queue import ConcurrentEditError, EditCycleLimitError, request_edit
    try:
        ok = request_edit(
            format_id=format_id,
            analyst_id=analyst_id,
            edit_note=edit_note,
            expected_version=expected_version,
        )
    except ConcurrentEditError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EditCycleLimitError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail=f"Format {format_id} not found")
    return _data_envelope({"format_id": format_id, "status": "EDIT_REQUESTED"})


@app.post("/api/v1/responses/{format_id}/submit-edit")
@limiter.limit(_rate_limit)
def submit_content_edit(
    request: Request,
    format_id: int,
    edited_text: str = Body(..., description="The revised content text"),
    analyst_id: str = Body(default="analyst"),
    expected_version: int | None = Body(default=None),
    _: str = Depends(_authorized_role),
):
    """Submit an edited version of a content format. Resets status to PENDING for re-review."""
    from app.services.approval_queue import ConcurrentEditError, submit_edit
    try:
        ok = submit_edit(
            format_id=format_id,
            edited_text=edited_text,
            analyst_id=analyst_id,
            expected_version=expected_version,
        )
    except ConcurrentEditError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(
            status_code=400,
            detail=f"Format {format_id} is not in EDIT_REQUESTED state",
        )
    return _data_envelope({"format_id": format_id, "status": "PENDING"})


@app.post("/api/v1/narratives/{narrative_id}/deploy")
@limiter.limit(_rate_limit)
def deploy_narrative(
    request: Request,
    narrative_id: int,
    channel_filter: list = Body(default=None, description="Optional list of channel IDs to deploy to"),
    format_ids: list = Body(default=None, description="Optional list of specific format IDs to deploy"),
    _: str = Depends(_authorized_role),
):
    """Deploy all APPROVED content formats for a narrative to live channels.

    Only APPROVED formats are deployed (approval_queue enforces this gate).
    Channels: logfile (always), webhook/twitter/telegram/whatsapp (if configured).

    Returns a deployment summary with per-channel results.
    """
    from app.deployment.deploy_responses import deploy_approved
    summary = deploy_approved(
        narrative_id=narrative_id,
        format_ids=format_ids or None,
        channel_filter=channel_filter or None,
    )
    return _data_envelope(summary)


@app.get("/api/v1/narratives/{narrative_id}/formats")
@limiter.limit(_rate_limit)
def get_narrative_formats(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    """Return all generated content formats for a narrative with approval status."""
    from app.response.content_generator import get_formats_for_narrative
    formats = get_formats_for_narrative(narrative_id)
    return ApiEnvelope(data={
        "narrative_id": narrative_id,
        "formats": formats,
        "count": len(formats),
    }).model_dump(mode="json")


@app.post("/api/v1/narratives/{narrative_id}/generate-formats")
@limiter.limit(_rate_limit)
def generate_narrative_formats(
    request: Request,
    narrative_id: int,
    mission_type: str | None = Query(default=None),
    _: str = Depends(_authorized_role),
):
    """Trigger multi-format content generation for a narrative.

    Generates all core formats (social_post, thread, article,
    image_prompt, audio_script, video_script) and adds them to the
    approval queue (status=PENDING).

    Returns the generated format metadata.
    """
    from app.response.content_generator import generate_all_formats
    from app.storage.db_provider import connect, return_connection
    import json as _json

    conn = connect()
    try:
        t_clause, t_params = tenant_clause()
        row = conn.execute(
            f"""
            SELECT id, label, posts_json, risk_level
            FROM generated_narratives
            WHERE id=? AND {t_clause}
            LIMIT 1
            """,
            (narrative_id, *t_params),
        ).fetchone()
    finally:
        return_connection(conn)

    if row is None:
        raise HTTPException(status_code=404, detail=f"Narrative {narrative_id} not found")

    label_raw = row[1] or ""
    posts = _json.loads(row[2] or "[]") if isinstance(row[2], str) else (row[2] or [])
    risk_level = row[3] or "MEDIUM"

    formats = generate_all_formats(
        narrative_id=narrative_id,
        label_raw=label_raw,
        posts=posts,
        risk_level=risk_level,
        mission_type=mission_type,
    )

    return ApiEnvelope(data={
        "narrative_id": narrative_id,
        "formats_generated": len(formats),
        "formats": {k: {"quality": v["quality"], "char_count": v["char_count"], "id": v["id"]}
                    for k, v in formats.items()},
    }).model_dump(mode="json")


@app.post("/api/v1/narratives/{narrative_id}/generate-variants")
@limiter.limit(_rate_limit)
def generate_narrative_variants(
    request: Request,
    narrative_id: int,
    format_type: str = Query(...),
    mission_type: str | None = Query(default=None),
    _: str = Depends(_authorized_role),
):
    from app.response.content_generator import generate_ab_variants
    from app.storage.db_provider import connect, return_connection
    import json as _json

    conn = connect()
    try:
        t_clause, t_params = tenant_clause()
        row = conn.execute(
            f"""
            SELECT id, label, posts_json, risk_level
            FROM generated_narratives
            WHERE id=? AND {t_clause}
            LIMIT 1
            """,
            (narrative_id, *t_params),
        ).fetchone()
    finally:
        return_connection(conn)

    if row is None:
        raise HTTPException(status_code=404, detail=f"Narrative {narrative_id} not found")

    label_raw = row[1] or ""
    posts = _json.loads(row[2] or "[]") if isinstance(row[2], str) else (row[2] or [])
    risk_level = row[3] or "MEDIUM"

    variants = generate_ab_variants(
        narrative_id=narrative_id,
        label_raw=label_raw,
        posts=posts,
        format_type=format_type,
        risk_level=risk_level,
        mission_type=mission_type,
    )

    return _data_envelope({
        "narrative_id": narrative_id,
        "format_type": format_type,
        "variants_generated": len(variants),
        "variants": {
            key: {"quality": value["quality"], "char_count": value["char_count"], "id": value["id"]}
            for key, value in variants.items()
        },
    })


@app.get("/api/v1/deployment/channels")
@limiter.limit(_rate_limit)
def list_deployment_channels(
    request: Request,
    _: str = Depends(_authorized_role),
):
    """Return the status of all registered deployment channels."""
    capabilities = get_runtime_capabilities()
    return _data_envelope({"channels": capabilities.get("deployment_channels", [])})


@app.get("/api/v1/deployment/preflight")
@limiter.limit(_rate_limit)
def deployment_preflight(
    request: Request,
    narrative_id: int = Query(..., ge=1),
    skip_approval_check: bool = Query(default=False),
    _: str = Depends(_authorized_role),
):
    from app.deployment.deployment_engine import DeploymentEngine

    engine = DeploymentEngine()
    return _data_envelope(
        engine.preflight(
            narrative_id=narrative_id,
            skip_approval_check=skip_approval_check,
        )
    )


@app.post("/api/v1/deployments/{deployment_id}/outcome")
@limiter.limit(_rate_limit)
def ingest_deployment_outcome(
    request: Request,
    deployment_id: int,
    body: dict = Body(...),
    _: str = Depends(_require_admin),
):
    from app.services.deployment_outcomes import ingest_channel_outcome

    result = ingest_channel_outcome(
        deployment_id,
        reach_estimate=body.get("reach_estimate"),
        outcome_status=body.get("deployment_status"),
        proof=body.get("proof") or {},
        analyst_id=body.get("analyst_id", "admin"),
    )
    return _data_envelope(result)


@app.post("/api/v1/deployments/{deployment_id}/suspend")
@limiter.limit(_rate_limit)
def suspend_deployment_endpoint(
    request: Request,
    deployment_id: int,
    body: dict = Body(default={}),
    _: str = Depends(_require_admin),
):
    from app.services.deployment_controls import suspend_deployment

    return _data_envelope(
        suspend_deployment(
            deployment_id=deployment_id,
            analyst_id=body.get("analyst_id", "admin"),
            reason=body.get("reason", ""),
        )
    )


@app.post("/api/v1/deployments/{deployment_id}/rollback")
@limiter.limit(_rate_limit)
def rollback_deployment_endpoint(
    request: Request,
    deployment_id: int,
    body: dict = Body(default={}),
    _: str = Depends(_require_admin),
):
    from app.services.deployment_controls import rollback_deployment

    return _data_envelope(
        rollback_deployment(
            deployment_id=deployment_id,
            analyst_id=body.get("analyst_id", "admin"),
            reason=body.get("reason", ""),
        )
    )


# ── M4 — Measure: Trajectory, A/B Testing, ROI, Calibration ─────────────────

@app.get("/api/v1/narratives/{narrative_id}/trajectory")
@limiter.limit(_rate_limit)
def get_narrative_trajectory(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    """Return the NTI + velocity trajectory for a narrative.

    Shows snapshots at: pre_deploy, T+24h, T+72h, current.
    Use this to visualize whether a hostile narrative declined after intervention.
    """
    from app.services.trajectory_tracker import get_trajectory, compute_effectiveness
    trajectory = get_trajectory(narrative_id)
    effectiveness = compute_effectiveness(narrative_id)
    return ApiEnvelope(data={
        "narrative_id":  narrative_id,
        "trajectory":    trajectory,
        "effectiveness": effectiveness,
    }).model_dump(mode="json")


@app.get("/api/v1/narratives/{narrative_id}/priority-explanation")
@limiter.limit(_rate_limit)
def get_narrative_priority_explanation(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    from app.services.narrative_priority import get_priority_explanation

    return _data_envelope(get_priority_explanation(narrative_id))


@app.get("/api/v1/prioritization/profiles")
@limiter.limit(_rate_limit)
def list_prioritization_profiles(
    request: Request,
    _: str = Depends(_authorized_role),
):
    from app.services.prioritization_profiles import get_prioritization_profiles, get_mission_watchlists

    return _data_envelope(
        {
            **get_prioritization_profiles(),
            "mission_watchlists": get_mission_watchlists(),
        }
    )


@app.get("/api/v1/prioritization/alerts")
@limiter.limit(_rate_limit)
def list_prioritization_alerts(
    request: Request,
    profile_id: str | None = Query(default=None),
    _: str = Depends(_authorized_role),
):
    from app.services.prioritization_profiles import evaluate_threshold_alerts

    return _data_envelope(evaluate_threshold_alerts(profile_id=profile_id))


@app.get("/api/v1/narratives/detection-readiness")
@limiter.limit(_rate_limit)
def narrative_detection_readiness(request: Request, _: str = Depends(_authorized_role)):
    from app.services.narrative_detection_readiness import get_detection_readiness

    return _data_envelope(get_detection_readiness())


@app.get("/api/v1/metrics/roi")
@limiter.limit(_rate_limit)
def get_roi_metrics(
    request: Request,
    hours_back: int = Query(168, ge=1, le=720, description="Look-back window in hours (default 7 days)"),
    _: str = Depends(_authorized_role),
):
    """Return current ROI metrics: MTTD, MTTR, effectiveness, reach, threat distribution.

    This is the client-facing executive dashboard endpoint.
    Computes fresh metrics over the given time window and persists a snapshot.
    """
    from app.services.roi_metrics import compute_roi_metrics
    metrics = compute_roi_metrics(hours_back=hours_back)
    return ApiEnvelope(data=metrics).model_dump(mode="json")


@app.get("/api/v1/metrics/roi/trend")
@limiter.limit(_rate_limit)
def get_roi_trend(
    request: Request,
    limit: int = Query(30, ge=1, le=100, description="Number of historical snapshots to return"),
    _: str = Depends(_authorized_role),
):
    """Return historical ROI snapshots for trend charting.

    Returns snapshots in chronological order. Use this to power
    time-series charts showing system performance over time.
    """
    from app.services.roi_metrics import get_roi_trend
    trend = get_roi_trend(limit=limit)
    return ApiEnvelope(data={"trend": trend, "count": len(trend)}).model_dump(mode="json")


@app.post("/api/v1/narratives/{narrative_id}/feedback")
@limiter.limit(_rate_limit)
def submit_narrative_feedback(
    request: Request,
    narrative_id: int,
    feedback_type: str = Body(..., description="SCORE_TOO_HIGH | SCORE_TOO_LOW | MISCLASSIFIED | CORRECT"),
    analyst_id: str = Body(default="analyst"),
    reason: str = Body(default=""),
    _: str = Depends(_authorized_role),
):
    """Submit analyst feedback on a narrative's NTI score.

    Feedback accumulates and feeds the NTI calibration loop.
    When ≥10 feedbacks are recorded, suggest_weight_adjustments() will
    propose updated signal weights.

    feedback_type maps to NTI tier override:
        SCORE_TOO_HIGH  → downgrade by one tier
        SCORE_TOO_LOW   → upgrade by one tier
        MISCLASSIFIED   → override tier provided in reason field
        CORRECT         → no change — validates current score
    """
    from app.services.nti_calibration import record_analyst_feedback
    from app.intelligence.nti import get_nti_score

    # Resolve current tier to compute override
    score_row = get_nti_score(str(narrative_id))
    current_tier = (score_row.get("tier") or "MEDIUM") if score_row else "MEDIUM"
    _tier_ord = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

    feedback_type = feedback_type.upper()
    if feedback_type == "SCORE_TOO_HIGH":
        idx = max(0, _tier_ord.index(current_tier) - 1)
        override_tier = _tier_ord[idx]
    elif feedback_type == "SCORE_TOO_LOW":
        idx = min(3, _tier_ord.index(current_tier) + 1)
        override_tier = _tier_ord[idx]
    elif feedback_type == "CORRECT":
        override_tier = current_tier
    else:
        # MISCLASSIFIED — expect tier in reason
        override_tier = reason.upper() if reason.upper() in _tier_ord else current_tier

    ok = record_analyst_feedback(
        narrative_id=str(narrative_id),
        override_tier=override_tier,
        reason=f"[{feedback_type}] {reason}",
        analyst_id=analyst_id,
    )
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to record feedback")

    return ApiEnvelope(data={
        "narrative_id":   narrative_id,
        "feedback_type":  feedback_type,
        "original_tier":  current_tier,
        "override_tier":  override_tier,
        "analyst_id":     analyst_id,
    }).model_dump(mode="json")


@app.post("/api/v1/ab-tests")
@limiter.limit(_rate_limit)
def create_ab_test(
    request: Request,
    narrative_id: int = Body(...),
    format_id_a: int = Body(..., description="content_formats.id for variant A"),
    format_id_b: int = Body(..., description="content_formats.id for variant B"),
    channel_a: str = Body(..., description="Channel for variant A (e.g. 'twitter')"),
    channel_b: str = Body(..., description="Channel for variant B (e.g. 'reddit')"),
    _: str = Depends(_authorized_role),
):
    """Create an A/B test for two content variants deployed to different channels."""
    from app.services.ab_testing import create_test
    test_id = create_test(
        narrative_id=narrative_id,
        format_id_a=format_id_a,
        format_id_b=format_id_b,
        channel_a=channel_a,
        channel_b=channel_b,
    )
    return ApiEnvelope(data={"test_id": test_id, "narrative_id": narrative_id}).model_dump(mode="json")


@app.post("/api/v1/ab-tests/{test_id}/results")
@limiter.limit(_rate_limit)
def record_ab_result(
    request: Request,
    test_id: str,
    variant: str = Body(..., description="'A' or 'B'"),
    impressions: int = Body(default=0),
    engagements: int = Body(default=0),
    shares: int = Body(default=0),
    velocity_delta: float = Body(default=None),
    _: str = Depends(_authorized_role),
):
    """Record engagement results for one variant of an A/B test."""
    from app.services.ab_testing import record_result
    ok = record_result(
        test_id=test_id,
        variant=variant,
        impressions=impressions,
        engagements=engagements,
        shares=shares,
        velocity_delta=velocity_delta,
    )
    return ApiEnvelope(data={"test_id": test_id, "variant": variant, "recorded": ok}).model_dump(mode="json")


@app.get("/api/v1/ab-tests/{test_id}/winner")
@limiter.limit(_rate_limit)
def get_ab_winner(
    request: Request,
    test_id: str,
    _: str = Depends(_authorized_role),
):
    """Compute and return the winning variant for a completed A/B test.

    Uses velocity_delta as primary metric (hostile narrative deceleration),
    falling back to engagement rate. Applies Fisher's exact test where possible.
    """
    from app.services.ab_testing import compute_winner
    result = compute_winner(test_id)
    return ApiEnvelope(data=result).model_dump(mode="json")


@app.get("/api/v1/narratives/{narrative_id}/ab-tests")
@limiter.limit(_rate_limit)
def list_narrative_ab_tests(
    request: Request,
    narrative_id: int,
    _: str = Depends(_authorized_role),
):
    """Return all A/B tests for a narrative."""
    from app.services.ab_testing import list_tests
    tests = list_tests(narrative_id)
    return ApiEnvelope(data={"narrative_id": narrative_id, "tests": tests}).model_dump(mode="json")


@app.post("/api/v1/admin/calibrate")
@limiter.limit(_rate_limit)
def run_calibration(
    request: Request,
    activate: bool = Body(default=False, description="Auto-activate suggested weights if confidence is HIGH"),
    _: str = Depends(_require_admin),
):
    """Run NTI calibration: analyze feedback, suggest weight adjustments.

    If activate=true and upgrade/downgrade rate is unambiguously high (>40%),
    the suggested weights are saved and activated automatically.
    Requires admin role.
    """
    from app.services.nti_calibration import suggest_weight_adjustments, save_weight_set
    from datetime import datetime, timezone as _tz
    suggestions = suggest_weight_adjustments()
    activated = False

    if activate and suggestions.get("suggested_weights"):
        upgrade_rate   = suggestions.get("upgrade_rate", 0)
        downgrade_rate = suggestions.get("downgrade_rate", 0)
        # Only auto-activate if signal is strong
        if upgrade_rate > 0.40 or downgrade_rate > 0.40:
            name = f"auto_calibrated_{datetime.now(_tz.utc).strftime('%Y%m%d_%H%M')}"
            ok = save_weight_set(
                name=name,
                weights=suggestions["suggested_weights"],
                notes=f"Auto-calibrated: {suggestions.get('suggestion', '')}",
                activate=True,
            )
            activated = ok
            if ok:
                logger.info("NTI weights auto-calibrated and activated: %s", name)

    return ApiEnvelope(data={**suggestions, "activated": activated}).model_dump(mode="json")


@app.post("/api/v1/admin/trajectory/collect")
@limiter.limit(_rate_limit)
def collect_trajectory_snapshots(
    request: Request,
    _: str = Depends(_require_admin),
):
    """Manually trigger collection of due trajectory snapshots (T+24h, T+72h).

    Normally runs automatically at the end of each pipeline run.
    Call this to collect overdue snapshots between pipeline runs.
    """
    from app.services.trajectory_tracker import collect_pending_snapshots
    counts = collect_pending_snapshots()
    return ApiEnvelope(data={"collected": counts}).model_dump(mode="json")


@app.post("/api/v1/admin/ontology/infer")
@limiter.limit(_rate_limit)
def ontology_run_inference(
    request: Request,
    _: str = Depends(_require_admin),
):
    """Manually trigger ontology relationship inference.

    Normally runs automatically every 6 purge cycles (~6h).
    Use this to trigger immediately after loading a batch of narratives.
    """
    from app.ontology.relationship_inference import run_inference
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        with conn.cursor() as cur:
            result = run_inference(cur)
        conn.commit()
    finally:
        return_connection(conn)
    return AdminActionResponse(
        action="ontology_infer",
        status="success",
        detail=f"Inference complete — {result['total_edges']} edges written",
        metadata=result,
    ).model_dump(mode="json")


# ── RBAC endpoints ────────────────────────────────────────────────────────────

@app.get("/api/v1/rbac/roles")
@limiter.limit(_rate_limit)
def list_rbac_roles(request: Request, _: str = Depends(_require_admin)):
    """List all defined RBAC roles with permission counts."""
    from app.services.rbac import list_roles
    return ApiEnvelope(data=list_roles(), total=None, limit=None, offset=None).model_dump(mode="json")


@app.post("/api/v1/rbac/assign")
@limiter.limit(_rate_limit)
def assign_rbac_role(
    request: Request,
    body: dict = Body(...),
    _: str = Depends(_require_admin),
):
    """Assign an RBAC role to an API key.

    Body: {"api_key": "...", "role": "analyst", "description": "..."}
    Roles: viewer | analyst | operator | admin | super_admin
    """
    from app.services.rbac import assign_key_role, ROLES  # type: ignore[attr-defined]
    from app.services.rbac import list_roles
    api_key = body.get("api_key", "").strip()
    role = body.get("role", "").strip()
    description = body.get("description", "")
    valid_roles = [r["role"] for r in list_roles()]
    if not api_key:
        raise HTTPException(status_code=400, detail="api_key is required")
    if role not in valid_roles:
        raise HTTPException(status_code=400, detail=f"role must be one of: {valid_roles}")
    assign_key_role(api_key, role, description=description)
    audit_auth_attempt(
        actor_type="admin",
        actor_id="admin",
        role="admin",
        status="success",
        resource="rbac",
        detail=f"Assigned role={role} to key hash",
    )
    return AdminActionResponse(
        action="rbac_assign",
        status="success",
        detail=f"Role '{role}' assigned",
        metadata={"role": role},
    ).model_dump(mode="json")


# ── Audit log export endpoint ─────────────────────────────────────────────────

@app.get("/api/v1/audit/export")
@limiter.limit(_rate_limit)
def export_audit_log(
    request: Request,
    limit: int = Query(default=1000, ge=1, le=10000),
    offset: int = Query(default=0, ge=0),
    _: str = Depends(_require_admin),
):
    """Export the full audit log as a signed JSON document for client delivery.

    Returns:
        {exported_at, tenant_id, record_count, records: [...], signature: "HMAC-SHA256:<hex>"}

    The signature covers exported_at + tenant_id + record_count + records (JSON).
    Clients can verify integrity using the shared AUDIT_EXPORT_SECRET env var.
    """
    import hashlib
    import hmac
    import json
    import os
    from datetime import datetime, timezone

    from app.storage.audit_repository import get_recent_audit_events

    frame, total = get_recent_audit_events(limit=limit, offset=offset)
    records = frame.fillna("").to_dict(orient="records")

    exported_at = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()

    payload = {
        "exported_at": exported_at,
        "tenant_id": tenant_id,
        "record_count": len(records),
        "records": records,
    }

    # HMAC-SHA256 signature for integrity verification
    secret = os.environ.get("AUDIT_EXPORT_SECRET", "")
    body_bytes = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    if secret:
        sig = hmac.new(secret.encode(), body_bytes, hashlib.sha256).hexdigest()
        signature = f"HMAC-SHA256:{sig}"
    else:
        signature = "unsigned"

    audit_auth_attempt(
        actor_type="admin",
        actor_id="admin",
        role="admin",
        status="success",
        resource="audit_log",
        detail=f"export limit={limit} offset={offset} records={len(records)}",
    )
    payload["signature"] = signature
    return payload


@app.post("/api/v1/admin/dsar/delete")
@limiter.limit(_rate_limit)
def admin_dsar_delete(
    request: Request,
    body: DsarDeleteRequest,
    _: str = Depends(_require_admin),
):
    from app.services.dsar import delete_subject

    report = delete_subject(
        body.entity_ref,
        dry_run=body.dry_run,
        analyst_id=body.analyst_id,
    )
    return {
        "entity_ref": report.entity_ref,
        "tenant_id": report.tenant_id,
        "analyst_id": report.analyst_id,
        "dry_run": report.dry_run,
        "success": report.success,
        "rows_deleted": report.rows_deleted,
        "errors": report.errors,
        "total_rows": report.total_rows(),
    }


# ── Data lineage endpoints ────────────────────────────────────────────────────

@app.get("/api/v1/lineage/{target_type}/{target_id}")
@limiter.limit(_rate_limit)
def get_lineage(
    request: Request,
    target_type: str,
    target_id: str,
    chain: bool = Query(default=False, description="Walk full provenance chain (may be slow for deep graphs)"),
    _: str = Depends(_require_admin),
):
    """Return data lineage for a pipeline object.

    target_type: narrative | nti_score | response | deployment | collector_run
    target_id:   the object's ID
    chain=true:  walk backwards to root (full provenance)
    """
    from app.storage.lineage_repository import get_lineage as _get_lineage, get_lineage_chain, export_lineage_report
    if chain:
        report = export_lineage_report(target_type=target_type, target_id=target_id)
        return report
    edges = _get_lineage(target_type=target_type, target_id=target_id)
    return ApiEnvelope(data=edges, total=len(edges), limit=None, offset=None).model_dump(mode="json")


@app.get("/api/v1/lineage/trace/{trace_id}")
@limiter.limit(_rate_limit)
def get_lineage_by_trace(
    request: Request,
    trace_id: str,
    _: str = Depends(_require_admin),
):
    """Return all lineage edges belonging to a distributed trace ID."""
    from app.storage.lineage_repository import get_lineage_by_trace as _get_by_trace
    edges = _get_by_trace(trace_id)
    return ApiEnvelope(data=edges, total=len(edges), limit=None, offset=None).model_dump(mode="json")


# ── Control plane endpoints (Phase 5A) ────────────────────────────────────────

class NodeRegistrationRequest(BaseModel):
    node_id:        str
    node_name:      str | None = None
    environment:    str = "cloud"
    nos_version:    str | None = None
    schema_version: int | None = None
    hub_url:        str | None = None
    cert_pem:       str | None = None


class HeartbeatRequest(BaseModel):
    node_id:        str
    nos_version:    str | None = None
    status:         str = "active"
    active_workers: int | None = None
    queue_depth:    int | None = None
    cpu_pct:        float | None = None
    mem_mb:         float | None = None
    uptime_seconds: int | None = None
    error_count:    int | None = None


@app.post("/api/v1/control/register", status_code=201, tags=["control-plane"])
@limiter.limit(_rate_limit)
async def control_register_node(
    request: Request,
    body: NodeRegistrationRequest,
    _: str = Depends(_require_admin),
):
    """Register or update a peer node. Verifies node identity signature."""
    from app.services.node_auth import verify_node_request
    from app.storage.deployment_registry import register_node, set_trust_tier, TIER_TRUSTED, TIER_UNTRUSTED

    node_id   = request.headers.get("X-NOS-Node-Id", body.node_id)
    timestamp = request.headers.get("X-NOS-Timestamp", "")
    signature = request.headers.get("X-NOS-Signature", "")
    raw_body  = await request.body()

    auth = verify_node_request(node_id, timestamp, signature, raw_body, cert_pem=body.cert_pem)
    if not auth.ok:
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail=f"Node auth failed: {auth.reason}")

    register_node(
        node_id=body.node_id,
        node_name=body.node_name,
        environment=body.environment,
        nos_version=body.nos_version,
        schema_version=body.schema_version,
        hub_url=body.hub_url,
        cert_fingerprint=body.node_id,
        trust_tier=auth.trust_tier,
    )
    # Store cert in node_certificates if provided and verified
    if body.cert_pem and auth.reason == "verified":
        try:
            from app.storage.database import get_connection
            from app.storage.sql_backend import execute as _exec
            from datetime import datetime, timezone, timedelta
            conn = get_connection()
            now = datetime.now(timezone.utc).isoformat()
            expires = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
            _exec(conn,
                "INSERT OR REPLACE INTO node_certificates "
                "(node_id, cert_pem, private_key_pem, issued_at, expires_at, environment, active) "
                "VALUES (?, ?, '', ?, ?, ?, 1)",
                (body.node_id, body.cert_pem, now, expires, body.environment),
            )
            conn.commit()
        except Exception:
            pass

    return {"registered": True, "node_id": body.node_id, "trust_tier": auth.trust_tier}


@app.post("/api/v1/control/heartbeat", tags=["control-plane"])
@limiter.limit(_rate_limit)
async def control_heartbeat(
    request: Request,
    body: HeartbeatRequest,
    _: str = Depends(_require_admin),
):
    """Accept a heartbeat. Verifies node identity signature."""
    from app.services.node_auth import verify_node_request
    from app.storage.deployment_registry import record_telemetry

    node_id   = request.headers.get("X-NOS-Node-Id", body.node_id)
    timestamp = request.headers.get("X-NOS-Timestamp", "")
    signature = request.headers.get("X-NOS-Signature", "")
    raw_body  = await request.body()

    auth = verify_node_request(node_id, timestamp, signature, raw_body)
    if not auth.ok:
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail=f"Node auth failed: {auth.reason}")

    record_telemetry(
        body.node_id,
        nos_version=body.nos_version,
        status=body.status,
        active_workers=body.active_workers,
        queue_depth=body.queue_depth,
        cpu_pct=body.cpu_pct,
        mem_mb=body.mem_mb,
        uptime_seconds=body.uptime_seconds,
        error_count=body.error_count,
    )
    return {"acknowledged": True}


@app.get("/api/v1/control/status", tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_fleet_status(
    request: Request,
    status: str | None = Query(default=None),
    _: str = Depends(_require_admin),
):
    """Return fleet health and node list."""
    from app.storage.deployment_registry import get_fleet_health, list_nodes
    health = get_fleet_health()
    nodes = list_nodes(status=status)
    return {"health": health, "nodes": nodes}


class UpgradeRequest(BaseModel):
    node_id:       str
    to_version:    str
    from_version:  str | None = None
    initiated_by:  str = "control_plane"


@app.post("/api/v1/control/upgrade", status_code=202, tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_trigger_upgrade(
    request: Request,
    body: UpgradeRequest,
    _: str = Depends(_require_admin),
):
    """Create an upgrade operation record for a node."""
    from app.storage.deployment_registry import (
        create_upgrade_operation,
        update_node_status,
        STATUS_UPGRADING,
    )
    op_id = create_upgrade_operation(
        body.node_id,
        operation_type="upgrade",
        from_version=body.from_version,
        to_version=body.to_version,
        initiated_by=body.initiated_by,
    )
    update_node_status(body.node_id, STATUS_UPGRADING)
    return {"operation_id": op_id, "status": "pending"}


class RollbackRequest(BaseModel):
    node_id:      str
    to_version:   str
    rollback_of:  str | None = None
    initiated_by: str = "control_plane"


@app.post("/api/v1/control/rollback", status_code=202, tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_trigger_rollback(
    request: Request,
    body: RollbackRequest,
    _: str = Depends(_require_admin),
):
    """Create a rollback operation record for a node."""
    from app.storage.deployment_registry import create_upgrade_operation, update_node_status, STATUS_UPGRADING
    op_id = create_upgrade_operation(
        body.node_id,
        operation_type="rollback",
        to_version=body.to_version,
        initiated_by=body.initiated_by,
        rollback_of=body.rollback_of,
    )
    update_node_status(body.node_id, STATUS_UPGRADING)
    return {"operation_id": op_id, "status": "pending"}


@app.get("/api/v1/control/upgrade-history/{node_id}", tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_upgrade_history(
    request: Request,
    node_id: str,
    limit: int = Query(default=20, le=100),
    _: str = Depends(_require_admin),
):
    """Return upgrade/rollback history for a node."""
    from app.storage.deployment_registry import list_upgrade_history
    history = list_upgrade_history(node_id, limit=limit)
    return ApiEnvelope(data=history, total=len(history), limit=limit, offset=None).model_dump(mode="json")


# ── Policy runtime endpoints (Phase 5B) ───────────────────────────────────────

class PolicyPushRequest(BaseModel):
    policy_type:  str
    semver:       str
    content:      dict
    environment:  str = "all"
    description:  str | None = None


@app.post("/api/v1/admin/policy/push", status_code=201, tags=["policy"])
@limiter.limit(_rate_limit)
def policy_push(
    request: Request,
    body: PolicyPushRequest,
    _: str = Depends(_require_admin),
):
    """Push a new policy version bundle (control plane service account only)."""
    from app.storage.policy_repository import push_policy_version, activate_policy_version
    policy_id = push_policy_version(
        policy_type=body.policy_type,
        semver=body.semver,
        content=body.content,
        environment=body.environment,
        description=body.description,
    )
    # Auto-activate when pushed
    activate_policy_version(body.policy_type, policy_id, environment=body.environment)
    return {"policy_id": policy_id, "activated": True}


@app.get("/api/v1/admin/policy/active", tags=["policy"])
@limiter.limit(_rate_limit)
def policy_active(
    request: Request,
    policy_type: str = Query(...),
    environment: str = Query(default="all"),
    _: str = Depends(_require_admin),
):
    """Return the currently active policy version for a type + environment."""
    from app.storage.policy_repository import get_active_policy
    record = get_active_policy(policy_type, environment=environment)
    if not record:
        return {"active": None}
    # Omit raw content_json from response
    record.pop("content_json", None)
    return {"active": record}


@app.get("/api/v1/admin/policy/versions", tags=["policy"])
@limiter.limit(_rate_limit)
def policy_versions(
    request: Request,
    policy_type: str | None = Query(default=None),
    environment: str | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    _: str = Depends(_require_admin),
):
    """List all policy versions (newest first)."""
    from app.storage.policy_repository import list_policy_versions
    versions = list_policy_versions(policy_type=policy_type, environment=environment, limit=limit)
    return ApiEnvelope(data=versions, total=len(versions), limit=limit, offset=None).model_dump(mode="json")


@app.get("/api/v1/admin/policy/audit", tags=["policy"])
@limiter.limit(_rate_limit)
def policy_audit_log(
    request: Request,
    policy_id: str | None = Query(default=None),
    actor_id: str | None = Query(default=None),
    limit: int = Query(default=100, le=500),
    _: str = Depends(_require_admin),
):
    """Query the immutable policy evaluation audit log."""
    from app.storage.policy_repository import get_policy_audit_log
    entries = get_policy_audit_log(policy_id=policy_id, actor_id=actor_id, limit=limit)
    return ApiEnvelope(data=entries, total=len(entries), limit=limit, offset=None).model_dump(mode="json")


# ── Operation lifecycle endpoints (Phase 5 Gap 3.2) ───────────────────────────

class OperationStatusRequest(BaseModel):
    node_id:          str
    state:            str                  # running | success | failed | cancelled
    error_detail:     str | None = None
    verified_version: str | None = None


@app.get("/api/v1/control/operations/pending", tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_get_pending_operations(
    request: Request,
    node_id: str = Query(...),
    _: str = Depends(_require_admin),
):
    """Node polls for pending upgrade/rollback operations assigned to it."""
    from app.storage.operation_repository import get_pending_operations
    ops = get_pending_operations(node_id)
    return ApiEnvelope(data=ops, total=len(ops), limit=None, offset=None).model_dump(mode="json")


@app.post("/api/v1/control/operations/{operation_id}/status", tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_update_operation_status(
    request: Request,
    operation_id: str,
    body: OperationStatusRequest,
    _: str = Depends(_require_admin),
):
    """Node reports execution state transition for an upgrade/rollback operation."""
    from app.storage.operation_repository import (
        STATE_RUNNING, STATE_SUCCESS, STATE_FAILED, STATE_CANCELLED,
        acknowledge_operation, complete_operation, transition_operation,
    )
    from fastapi import HTTPException
    try:
        if body.state == STATE_RUNNING:
            acknowledge_operation(
                operation_id, body.node_id,
                verified_version=body.verified_version,
            )
        elif body.state in (STATE_SUCCESS, STATE_FAILED):
            complete_operation(
                operation_id,
                success=(body.state == STATE_SUCCESS),
                error_detail=body.error_detail,
                verified_version=body.verified_version,
            )
        elif body.state == STATE_CANCELLED:
            transition_operation(operation_id, STATE_CANCELLED)
        else:
            raise HTTPException(status_code=400, detail=f"Invalid state: {body.state!r}")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"operation_id": operation_id, "state": body.state}


@app.get("/api/v1/control/operations/{operation_id}", tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_get_operation(
    request: Request,
    operation_id: str,
    _: str = Depends(_require_admin),
):
    """Return the current state and details of a specific operation."""
    from app.storage.operation_repository import get_operation
    from fastapi import HTTPException
    op = get_operation(operation_id)
    if not op:
        raise HTTPException(status_code=404, detail="Operation not found")
    return op


# ── Policy distribution + drift detection (Phase 5 Gap 3.4) ──────────────────

class PolicyAckRequest(BaseModel):
    node_id:               str
    policy_type:           str
    environment:           str = "all"
    acknowledged_policy_id: str


@app.post("/api/v1/control/policy/ack", tags=["control-plane"])
@limiter.limit(_rate_limit)
def control_policy_ack(
    request: Request,
    body: PolicyAckRequest,
    _: str = Depends(_require_admin),
):
    """Node acknowledges receipt and activation of a policy version."""
    from app.storage.database import get_connection
    from app.storage.sql_backend import execute as _exec
    from app.services.tenant_context import get_tenant_id
    from datetime import datetime, timezone

    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()

    # Resolve the currently assigned policy_id for this type+env
    from app.storage.policy_repository import get_active_policy
    active = get_active_policy(body.policy_type, body.environment)
    assigned_id = active["policy_id"] if active else body.acknowledged_policy_id

    _exec(conn,
        """
        INSERT INTO policy_node_state
        (node_id, policy_type, environment, assigned_policy_id,
         acknowledged_policy_id, acknowledged_at, delivery_status, tenant_id, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'delivered', ?, ?)
        ON CONFLICT(node_id, policy_type, environment, tenant_id) DO UPDATE SET
            acknowledged_policy_id=excluded.acknowledged_policy_id,
            acknowledged_at=excluded.acknowledged_at,
            delivery_status='delivered',
            updated_at=excluded.updated_at
        """,
        (body.node_id, body.policy_type, body.environment,
         assigned_id, body.acknowledged_policy_id, now, tenant_id, now),
    )
    conn.commit()
    drifted = assigned_id != body.acknowledged_policy_id
    return {"acknowledged": True, "drifted": drifted}


@app.get("/api/v1/admin/policy/drift", tags=["policy"])
@limiter.limit(_rate_limit)
def policy_drift_report(
    request: Request,
    policy_type: str | None = Query(default=None),
    _: str = Depends(_require_admin),
):
    """Return nodes whose acknowledged policy differs from the assigned version."""
    from app.storage.database import get_connection
    from app.storage.sql_backend import read_sql_query as _rsq
    from app.services.tenant_context import get_tenant_id

    conn = get_connection()
    filters = ["tenant_id=?",
               "acknowledged_policy_id IS NOT NULL",
               "assigned_policy_id != acknowledged_policy_id"]
    params = [get_tenant_id()]
    if policy_type:
        filters.append("policy_type=?"); params.append(policy_type)

    where = "WHERE " + " AND ".join(filters)
    frame = _rsq(
        f"SELECT node_id, policy_type, environment, assigned_policy_id, "
        f"acknowledged_policy_id, acknowledged_at, delivery_status "
        f"FROM policy_node_state {where} ORDER BY updated_at DESC",
        conn, params=tuple(params),
    )
    drifted = frame.to_dict("records")
    return {"drifted_count": len(drifted), "nodes": drifted}


# ── Audit log integrity (Phase 5 Gap 3.5) ─────────────────────────────────────

@app.get("/api/v1/admin/audit/verify-chain", tags=["audit"])
@limiter.limit(_rate_limit)
def audit_verify_chain(
    request: Request,
    table: str = Query(default="policy_audit_log",
                       description="Table to verify: policy_audit_log | audit_events"),
    _: str = Depends(_require_admin),
):
    """Verify the cryptographic hash chain of an audit log table.

    Returns whether the chain is intact and, if broken, the row id where
    the first violation occurs.
    """
    from app.services.audit_chain import verify_audit_chain
    from fastapi import HTTPException
    allowed_tables = {"policy_audit_log", "audit_events"}
    if table not in allowed_tables:
        raise HTTPException(status_code=400, detail=f"table must be one of {sorted(allowed_tables)}")
    result = verify_audit_chain(table)
    return {
        "table":        table,
        "valid":        result.valid,
        "rows_checked": result.rows_checked,
        "broken_at_id": result.broken_at_id,
        "reason":       result.reason,
    }


@app.post("/api/v1/admin/audit/backfill-chain", status_code=202, tags=["audit"])
@limiter.limit(_rate_limit)
def audit_backfill_chain(
    request: Request,
    table: str = Query(default="policy_audit_log"),
    _: str = Depends(_require_admin),
):
    """Backfill chain_hash for pre-migration audit rows (idempotent, one-time op)."""
    from app.services.audit_chain import backfill_chain_hashes
    from fastapi import HTTPException
    allowed_tables = {"policy_audit_log", "audit_events"}
    if table not in allowed_tables:
        raise HTTPException(status_code=400, detail=f"table must be one of {sorted(allowed_tables)}")
    updated = backfill_chain_hashes(table)
    return {"table": table, "rows_updated": updated}


# ── Federation endpoints (Phase 5C) ───────────────────────────────────────────

class FederationHandshakeRequest(BaseModel):
    initiator_node_id:  str
    initiator_cert_pem: str
    initiator_endpoint: str
    proposed_tier:      int = 1
    nos_version:        str | None = None
    handshake_id:       str | None = None


class FederationInitiateRequest(BaseModel):
    peer_url:      str
    proposed_tier: int = 1


class FederationPeerTrustRequest(BaseModel):
    trust_tier: int


class FederationSignalRequest(BaseModel):
    signal_type:  str
    instance_id:  str
    narrative_id: str
    score:        float
    confidence:   float
    metadata:     dict = {}
    timestamp:    str | None = None


@app.post("/api/v1/federation/handshake/receive", tags=["federation"])
@limiter.limit(_rate_limit)
async def federation_receive_handshake(
    request: Request,
    body: FederationHandshakeRequest,
    _: str = Depends(_require_admin),
):
    """Receive and process an inbound handshake from a peer NOS node.
    Verifies node identity headers, validates cert fingerprint, registers peer.
    """
    from app.services.node_auth import verify_node_request
    from app.services.federation_handshake import receive_handshake
    from fastapi import HTTPException

    # Verify the sender's node identity
    node_id   = request.headers.get("X-NOS-Node-Id", body.initiator_node_id)
    timestamp = request.headers.get("X-NOS-Timestamp", "")
    signature = request.headers.get("X-NOS-Signature", "")
    raw_body  = await request.body()

    auth = verify_node_request(
        node_id, timestamp, signature, raw_body,
        cert_pem=body.initiator_cert_pem,
    )
    if not auth.ok:
        raise HTTPException(status_code=401, detail=f"Node auth failed: {auth.reason}")

    try:
        response = receive_handshake(
            body.initiator_node_id,
            body.initiator_cert_pem,
            body.initiator_endpoint,
            proposed_tier=body.proposed_tier,
            nos_version=body.nos_version,
            handshake_id=body.handshake_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return response


@app.post("/api/v1/federation/handshake/initiate", status_code=202, tags=["federation"])
@limiter.limit(_rate_limit)
def federation_initiate_handshake(
    request: Request,
    body: FederationInitiateRequest,
    _: str = Depends(_require_admin),
):
    """Initiate a handshake with a remote NOS node at peer_url."""
    from app.services.federation_handshake import initiate_handshake
    from fastapi import HTTPException
    try:
        result = initiate_handshake(body.peer_url, proposed_tier=body.proposed_tier)
        return {"handshake": "completed", **result}
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/v1/federation/peers", tags=["federation"])
@limiter.limit(_rate_limit)
def federation_list_peers(
    request: Request,
    status: str | None = Query(default=None),
    trust_tier: int | None = Query(default=None),
    _: str = Depends(_require_admin),
):
    """List all registered federation peers."""
    from app.storage.federation_registry import list_peers
    peers = list_peers(status=status, trust_tier=trust_tier)
    return ApiEnvelope(data=peers, total=len(peers), limit=None, offset=None).model_dump(mode="json")


@app.post("/api/v1/federation/peers/{node_id}/trust", tags=["federation"])
@limiter.limit(_rate_limit)
def federation_set_peer_trust(
    request: Request,
    node_id: str,
    body: FederationPeerTrustRequest,
    _: str = Depends(_require_admin),
):
    """Set trust tier for a federation peer. Tier -1 immediately blocks the peer."""
    from app.storage.federation_registry import set_peer_trust
    from fastapi import HTTPException
    if body.trust_tier not in {-1, 0, 1, 2, 3}:
        raise HTTPException(status_code=400, detail="trust_tier must be -1, 0, 1, 2, or 3")
    set_peer_trust(node_id, body.trust_tier)
    return {"node_id": node_id, "trust_tier": body.trust_tier}


@app.post("/api/v1/federation/signal", tags=["federation"])
@limiter.limit(_rate_limit)
async def federation_receive_signal(
    request: Request,
    body: FederationSignalRequest,
    _: str = Depends(_require_admin),
):
    """Receive an inbound federated signal. Trust is enforced before acceptance.
    Raw content is never accepted — scores and metadata only.
    """
    from app.services.federation_agent import FederationSignal, receive_signal, get_federation_config
    from app.services.federation_trust import assert_no_raw_content
    from fastapi import HTTPException

    # Per-peer rate limiting: max 1000 signals/hour = ~0.278/sec, burst 20
    _FEDERATION_SIGNAL_RATE = 1000 / 3600  # tokens per second
    _FEDERATION_SIGNAL_BURST = 20
    peer_id = body.instance_id or request.client.host if request.client else "unknown"
    try:
        from app.services.rate_limiter import TokenBucket
        _peer_buckets: dict = getattr(federation_receive_signal, "_peer_buckets", {})
        if peer_id not in _peer_buckets:
            _peer_buckets[peer_id] = TokenBucket(_FEDERATION_SIGNAL_RATE, _FEDERATION_SIGNAL_BURST)
            federation_receive_signal._peer_buckets = _peer_buckets  # type: ignore[attr-defined]
        if not _peer_buckets[peer_id].consume():
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded for peer {peer_id[:16]} — max 1000 signals/hour",
            )
    except HTTPException:
        raise
    except Exception:
        pass  # rate limiter unavailable — fail open

    # Block raw content at the boundary
    try:
        assert_no_raw_content(body.metadata)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Build signal
    from datetime import datetime, timezone as _tz
    signal = FederationSignal(
        signal_type=body.signal_type,
        instance_id=body.instance_id,
        narrative_id=body.narrative_id,
        score=body.score,
        confidence=body.confidence,
        metadata=body.metadata,
        timestamp=body.timestamp or datetime.now(_tz.utc).isoformat(),
    )

    # HMAC verification (if federation config is present)
    config = get_federation_config()
    if config:
        raw_body  = await request.body()
        sig_header = request.headers.get("X-NOS-Signature", "")
        verified_signal = receive_signal(raw_body, sig_header, config,
                                         sender_node_id=body.instance_id)
        if verified_signal is None:
            raise HTTPException(status_code=403, detail="Signal rejected: trust or signature check failed")
        signal = verified_signal

    # Node identity check (if cert headers present)
    node_id   = request.headers.get("X-NOS-Node-Id", "")
    timestamp = request.headers.get("X-NOS-Timestamp", "")
    signature_hdr = request.headers.get("X-NOS-Signature", "")
    if node_id and timestamp and signature_hdr:
        from app.services.node_auth import verify_node_request
        raw_body = await request.body()
        auth = verify_node_request(node_id, timestamp, signature_hdr, raw_body)
        if not auth.ok:
            raise HTTPException(status_code=401, detail=f"Node auth failed: {auth.reason}")

    return {"accepted": True, "signal_type": signal.signal_type, "narrative_id": signal.narrative_id}


@app.get("/api/v1/federation/topology", tags=["federation"])
@limiter.limit(_rate_limit)
def federation_topology(
    request: Request,
    _: str = Depends(_require_admin),
):
    """Return the federation topology: this node + all known peers with trust tiers."""
    from app.services.federation_topology import get_topology
    return get_topology()


@app.get("/api/v1/federation/signals/log", tags=["federation"])
@limiter.limit(_rate_limit)
def federation_signal_log(
    request: Request,
    peer_node_id: str | None = Query(default=None),
    signal_type: str | None = Query(default=None),
    limit: int = Query(default=100, le=500),
    _: str = Depends(_require_admin),
):
    """Query the federation signal exchange audit log."""
    from app.storage.federation_registry import get_signal_log
    entries = get_signal_log(peer_node_id=peer_node_id, signal_type=signal_type, limit=limit)
    return ApiEnvelope(data=entries, total=len(entries), limit=limit, offset=None).model_dump(mode="json")
)
