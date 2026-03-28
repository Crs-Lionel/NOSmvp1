from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator


MAX_SOURCE_LENGTH = 120
MAX_COMMUNITY_LENGTH = 120
MAX_AUTHOR_LENGTH = 160
MAX_TITLE_LENGTH = 300
MAX_CONTENT_LENGTH = 12000
MAX_URL_LENGTH = 2048
MAX_ANALYSIS_LENGTH = 8000
MAX_ERROR_LENGTH = 2000


def _clean_text(value: str | None, max_length: int) -> str | None:
    if value is None:
        return None
    normalized = " ".join(str(value).split()).strip()
    if not normalized:
        return None
    return normalized[:max_length]


class EventRecord(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    event_id: str = Field(min_length=1, max_length=120)
    fingerprint: str = Field(min_length=1, max_length=128)
    platform: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=MAX_SOURCE_LENGTH)
    community: str | None = Field(default=None, max_length=MAX_COMMUNITY_LENGTH)
    author: str | None = Field(default=None, max_length=MAX_AUTHOR_LENGTH)
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    content: str = Field(min_length=1, max_length=MAX_CONTENT_LENGTH)
    url: str | None = Field(default=None, max_length=MAX_URL_LENGTH)
    created_at: str
    language: str = Field(min_length=2, max_length=16)
    metadata: dict = Field(default_factory=dict)
    analysis: str | None = Field(default=None, max_length=MAX_ANALYSIS_LENGTH)
    legacy_narrative_id: int | None = None

    @field_validator("source", "community", "author", "title", "content", "url", "analysis", mode="before")
    @classmethod
    def normalize_strings(cls, value, info):
        limits = {
            "source": MAX_SOURCE_LENGTH,
            "community": MAX_COMMUNITY_LENGTH,
            "author": MAX_AUTHOR_LENGTH,
            "title": MAX_TITLE_LENGTH,
            "content": MAX_CONTENT_LENGTH,
            "url": MAX_URL_LENGTH,
            "analysis": MAX_ANALYSIS_LENGTH,
        }
        return _clean_text(value, limits[info.field_name])

    @field_validator("created_at", mode="before")
    @classmethod
    def normalize_created_at(cls, value):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).isoformat()

        normalized = _clean_text(value, 80)
        if not normalized:
            raise ValueError("created_at is required")

        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()


class CollectorRunRecord(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    collector_name: str = Field(min_length=1, max_length=80)
    status: str = Field(min_length=1, max_length=20)
    started_at: str
    finished_at: str
    error_message: str | None = Field(default=None, max_length=MAX_ERROR_LENGTH)

    @field_validator("collector_name", "error_message", mode="before")
    @classmethod
    def normalize_text_fields(cls, value, info):
        limit = 80 if info.field_name == "collector_name" else MAX_ERROR_LENGTH
        return _clean_text(value, limit)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str):
        normalized = value.lower()
        if normalized not in {"success", "failed"}:
            raise ValueError("status must be success or failed")
        return normalized

    @field_validator("started_at", "finished_at", mode="before")
    @classmethod
    def normalize_timestamps(cls, value):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).isoformat()

        normalized = _clean_text(value, 80)
        if not normalized:
            raise ValueError("timestamp is required")

        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
