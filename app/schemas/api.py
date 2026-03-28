from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PaginationMeta(BaseModel):
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    count: int = Field(ge=0)
    total: int = Field(ge=0)
    has_more: bool
    next_offset: int | None = Field(default=None, ge=0)


class ApiEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[dict[str, Any]]
    pagination: PaginationMeta
    filters: dict[str, Any] = Field(default_factory=dict)


class AuditLogRecordModel(BaseModel):
    actor_type: str
    actor_id: str
    role: str
    action: str
    status: str
    resource: str
    detail: str | None = None
    created_at: str
    correlation_id: str | None = None


class WorkerHeartbeatModel(BaseModel):
    worker_name: str
    worker_kind: str
    queue_backend: str
    status: str
    heartbeat_at: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class AdminQueueClearRequest(BaseModel):
    queue_name: str | None = None


class AdminActionResponse(BaseModel):
    action: str
    status: str
    detail: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class NarrativeRecordModel(BaseModel):
    id: int
    label: str
    posts_json: list[str]
    actors_json: list[str]
    risk_level: str | None = None
    velocity: str | None = None
    created_at: str


class ResponseRecordModel(BaseModel):
    id: int
    narrative_id: int
    response_text: str
    status: str
    created_at: str


class DeploymentRecordModel(BaseModel):
    id: int
    narrative_id: int
    response_id: int
    channel: str
    deployment_status: str
    created_at: str


class GenerateResponseRequest(BaseModel):
    label: str
    posts: list[str]
    actors: list[str] = Field(default_factory=list)
    risk_level: str | None = None


class DeployResponseRequest(BaseModel):
    narrative_id: int
    response_id: int
    channel: str = "api"


class WebhookEventRequest(BaseModel):
    """Validated payload for POST /api/v1/ingest/webhook/{source}."""
    title: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1, max_length=50_000)
    url: str = Field(default="")
    author: str = Field(default="")
    platform: str = Field(default="")
    created_at: str | None = Field(default=None, description="ISO 8601 datetime string")


class NTIScoreResponse(BaseModel):
    """Single NTI score record."""
    narrative_id: str
    nti_score: float
    confidence: float
    tier: str
    drivers: list[dict[str, Any]]
    missing_signals: list[str]
    weight_set_name: str
    computed_at: str


class NTIScoreListResponse(BaseModel):
    scores: list[dict[str, Any]]
    count: int


class NTIWeightsResponse(BaseModel):
    active: dict[str, Any]
    all_sets: list[dict[str, Any]]


class NTIFeedbackResponse(BaseModel):
    status: str
    narrative_id: str
    override_tier: str


class NTICalibrationResponse(BaseModel):
    feedback_summary: dict[str, Any]
    weight_suggestions: dict[str, Any]
