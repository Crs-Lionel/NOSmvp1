from pydantic import BaseModel, ConfigDict, Field, field_validator


class RuntimeConfigModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    app_env: str
    database_backend: str
    database_url: str = ""
    queue_backend: str
    queue_redis_url: str = ""
    log_level: str = "INFO"
    dashboard_username: str = ""
    dashboard_password: str = ""
    dashboard_host: str
    dashboard_session_ttl_minutes: int = Field(gt=0)
    api_viewer_key: str = ""
    api_admin_key: str = ""
    alert_webhook_url: str = ""
    request_timeout_seconds: int = Field(gt=0, le=120)
    request_retry_attempts: int = Field(ge=1, le=10)
    request_retry_backoff_seconds: float = Field(ge=0.0, le=30.0)
    db_statement_timeout_ms: int = Field(gt=0, le=120000)

    @field_validator("app_env")
    @classmethod
    def validate_app_env(cls, value: str):
        normalized = value.lower()
        if normalized not in {"local", "dev", "prod"}:
            raise ValueError("app_env must be one of: local, dev, prod")
        return normalized

    @field_validator("database_backend")
    @classmethod
    def validate_database_backend(cls, value: str):
        normalized = value.lower()
        if normalized not in {"sqlite", "postgres"}:
            raise ValueError("database_backend must be one of: sqlite, postgres")
        return normalized

    @field_validator("queue_backend")
    @classmethod
    def validate_queue_backend(cls, value: str):
        normalized = value.lower()
        if normalized not in {"memory", "noop", "sqlite", "database", "redis"}:
            raise ValueError("queue_backend must be one of: memory, noop, sqlite, database, redis")
        return normalized

    @field_validator("queue_redis_url")
    @classmethod
    def validate_queue_redis_url(cls, value: str):
        normalized = value.strip()
        if normalized and not normalized.startswith(("redis://", "rediss://")):
            raise ValueError("QUEUE_REDIS_URL must use redis:// or rediss://")
        return normalized

    @field_validator("alert_webhook_url")
    @classmethod
    def validate_alert_webhook_url(cls, value: str):
        normalized = value.strip()
        if normalized and not normalized.startswith("https://"):
            raise ValueError("ALERT_WEBHOOK_URL must use https://")
        return normalized

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str):
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ValueError("LOG_LEVEL must be one of: DEBUG, INFO, WARNING, ERROR")
        return normalized
