import logging
import os
from dataclasses import asdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
from pydantic import ValidationError

from app.schemas.runtime import RuntimeConfigModel

_settings_logger = logging.getLogger("narrative_os.settings")


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"
PLACEHOLDER_SECRET_VALUES = {
    "",
    "your_key",
    "your_token",
    "your_token_here",
    "replace_me",
    "changeme",
    "change_me",
    "test-key",
}


@dataclass(frozen=True)
class AppSettings:
    app_env: str
    project_root: Path
    database_backend: str
    database_url: str
    database_path: Path
    log_dir: Path
    log_level: str
    request_timeout_seconds: int
    request_retry_attempts: int
    request_retry_backoff_seconds: float
    db_statement_timeout_ms: int
    collector_max_workers: int
    openrouter_api_key: str
    llm_prompt_max_chars: int
    llm_circuit_breaker_failures: int
    llm_circuit_breaker_cooldown_seconds: int
    hf_token: str
    newsapi_key: str
    mediastack_key: str
    embedding_model_name: str
    embedding_model_path: str
    embedding_offline: bool
    embedding_fallback_mode: str
    queue_backend: str
    queue_redis_url: str
    dashboard_username: str
    dashboard_password: str
    dashboard_host: str
    dashboard_session_ttl_minutes: int
    api_viewer_key: str
    api_admin_key: str
    # Social media collector credentials
    twitter_bearer_token: str
    twitter_keywords: str
    twitter_max_results: int
    youtube_api_key: str
    youtube_keywords: str
    youtube_max_results: int
    # RSS collector
    rss_india_feeds: str
    rss_global_feeds: str
    rss_extra_keywords: str
    rss_max_per_feed: int
    # Kafka queue backend
    queue_kafka_bootstrap_servers: str
    queue_kafka_topic_prefix: str
    # Common Crawl collector
    commoncrawl_index: str
    commoncrawl_domains: str
    commoncrawl_max_per_domain: int
    # Ontology / entity extraction
    ontology_enabled: bool
    ontology_spacy_model: str
    # Dark web collector
    darkweb_enabled: bool
    darkweb_keywords: str
    darkweb_max_results: int
    tor_socks_proxy: str
    alert_failed_runs_threshold: int
    alert_unclassified_threshold: int
    alert_dead_letter_threshold: int
    alert_webhook_url: str
    alert_output_path: Path
    monitoring_output_path: Path
    # SMTP email alerting
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    alert_email_to: str
    rate_limit_per_minute: int
    auth_rate_limit_failures: int
    auth_rate_limit_window_seconds: int
    auth_rate_limit_retry_after_seconds: int
    cors_origins: str
    otel_exporter_otlp_endpoint: str
    otel_service_name: str
    db_pool_min_size: int
    db_pool_max_size: int
    data_retention_days: int
    audit_retention_days: int
    dashboard_totp_secret: str
    narrative_context: str  # e.g. "India", "US Elections 2024", "EU disinformation"
    approval_max_edit_cycles: int
    semantic_drift_neutral_pct_ceiling: float
    semantic_drift_low_risk_pct_ceiling: float


def _load_environment_values() -> dict[str, str]:
    base_values = {
        key: str(value)
        for key, value in dotenv_values(ENV_PATH).items()
        if value is not None
    }

    app_env = (os.environ.get("APP_ENV") or base_values.get("APP_ENV") or "local").strip().lower() or "local"
    env_profile_path = PROJECT_ROOT / f".env.{app_env}"
    profile_values = {}
    if env_profile_path.exists():
        profile_values = {
            key: str(value)
            for key, value in dotenv_values(env_profile_path).items()
            if value is not None
        }

    merged: dict[str, str] = {}
    merged.update(base_values)
    merged.update(profile_values)
    merged.update(os.environ)
    merged["APP_ENV"] = app_env

    # Overlay secrets from external provider (AWS Secrets Manager / Vault / env no-op)
    try:
        from app.services.secrets_provider import load_secrets
        secrets = load_secrets(merged)
        if secrets:
            merged.update(secrets)
    except Exception:  # noqa: BLE001
        pass  # Never let secrets provider failure block startup

    return merged


def _read_int(env: dict[str, str], name: str, default: int) -> int:
    raw_value = env.get(name)
    if raw_value in (None, ""):
        return default

    try:
        return int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _read_float(env: dict[str, str], name: str, default: float) -> float:
    raw_value = env.get(name)
    if raw_value in (None, ""):
        return default

    try:
        return float(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc


def _read_bool(env: dict[str, str], name: str, default: bool) -> bool:
    raw_value = env.get(name)
    if raw_value in (None, ""):
        return default

    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    env = _load_environment_values()
    app_env = env.get("APP_ENV", "local").strip().lower() or "local"

    database_path = Path(env.get("DATABASE_PATH", PROJECT_ROOT / "narratives.db"))
    log_dir = Path(env.get("LOG_DIR", PROJECT_ROOT / "logs"))
    alert_output_path = Path(
        env.get("ALERT_OUTPUT_PATH", log_dir / "alerts.jsonl")
    )
    monitoring_output_path = Path(
        env.get("MONITORING_OUTPUT_PATH", log_dir / "metrics.json")
    )

    return AppSettings(
        app_env=app_env,
        project_root=PROJECT_ROOT,
        database_backend=env.get("DATABASE_BACKEND", "sqlite").strip().lower(),
        database_url=env.get("DATABASE_URL", "").strip(),
        database_path=database_path,
        log_dir=log_dir,
        log_level=env.get("LOG_LEVEL", "INFO").strip().upper(),
        request_timeout_seconds=_read_int(env, "REQUEST_TIMEOUT_SECONDS", 15),
        request_retry_attempts=_read_int(env, "REQUEST_RETRY_ATTEMPTS", 3),
        request_retry_backoff_seconds=_read_float(env, "REQUEST_RETRY_BACKOFF_SECONDS", 1.0),
        db_statement_timeout_ms=_read_int(env, "DB_STATEMENT_TIMEOUT_MS", 10000),
        collector_max_workers=_read_int(env, "COLLECTOR_MAX_WORKERS", 6),
        openrouter_api_key=env.get("OPENROUTER_API_KEY", "").strip(),
        llm_prompt_max_chars=_read_int(env, "LLM_PROMPT_MAX_CHARS", 12000),
        llm_circuit_breaker_failures=_read_int(env, "LLM_CIRCUIT_BREAKER_FAILURES", 5),
        llm_circuit_breaker_cooldown_seconds=_read_int(env, "LLM_CIRCUIT_BREAKER_COOLDOWN_SECONDS", 120),
        hf_token=env.get("HF_TOKEN", "").strip(),
        newsapi_key=env.get("NEWSAPI_KEY", "").strip(),
        mediastack_key=env.get("MEDIASTACK_KEY", "").strip(),
        embedding_model_name=env.get(
            "EMBEDDING_MODEL_NAME",
            "sentence-transformers/all-MiniLM-L6-v2",
        ).strip(),
        embedding_model_path=env.get("EMBEDDING_MODEL_PATH", "").strip(),
        embedding_offline=_read_bool(env, "EMBEDDING_OFFLINE", False),
        embedding_fallback_mode=env.get("EMBEDDING_FALLBACK_MODE", "hash").strip(),
        queue_backend=env.get("QUEUE_BACKEND", "memory").strip().lower(),
        queue_redis_url=env.get("QUEUE_REDIS_URL", "").strip(),
        dashboard_username=env.get("DASHBOARD_USERNAME", "admin").strip(),
        dashboard_password=env.get("DASHBOARD_PASSWORD", "").strip(),
        dashboard_host=env.get("DASHBOARD_HOST", "localhost").strip(),
        dashboard_session_ttl_minutes=_read_int(env, "DASHBOARD_SESSION_TTL_MINUTES", 30),
        api_viewer_key=env.get("API_VIEWER_KEY", "").strip(),
        api_admin_key=env.get("API_ADMIN_KEY", "").strip(),
        twitter_bearer_token=env.get("TWITTER_BEARER_TOKEN", "").strip(),
        twitter_keywords=env.get("TWITTER_KEYWORDS", "").strip(),
        twitter_max_results=_read_int(env, "TWITTER_MAX_RESULTS", 50),
        youtube_api_key=env.get("YOUTUBE_API_KEY", "").strip(),
        youtube_keywords=env.get("YOUTUBE_KEYWORDS", "").strip(),
        youtube_max_results=_read_int(env, "YOUTUBE_MAX_RESULTS", 25),
        rss_india_feeds=env.get("RSS_INDIA_FEEDS", "").strip(),
        rss_global_feeds=env.get("RSS_GLOBAL_FEEDS", "").strip(),
        rss_extra_keywords=env.get("RSS_EXTRA_KEYWORDS", "").strip(),
        rss_max_per_feed=_read_int(env, "RSS_MAX_PER_FEED", 50),
        queue_kafka_bootstrap_servers=env.get("QUEUE_KAFKA_BOOTSTRAP_SERVERS", "localhost:9092").strip(),
        queue_kafka_topic_prefix=env.get("QUEUE_KAFKA_TOPIC_PREFIX", "narrative_os").strip(),
        commoncrawl_index=env.get("COMMONCRAWL_INDEX", "CC-MAIN-2024-51").strip(),
        commoncrawl_domains=env.get("COMMONCRAWL_DOMAINS", "").strip(),
        commoncrawl_max_per_domain=_read_int(env, "COMMONCRAWL_MAX_PER_DOMAIN", 10),
        ontology_enabled=_read_bool(env, "ONTOLOGY_ENABLED", True),
        ontology_spacy_model=env.get("ONTOLOGY_SPACY_MODEL", "en_core_web_sm").strip(),
        darkweb_enabled=_read_bool(env, "DARKWEB_ENABLED", False),
        darkweb_keywords=env.get("DARKWEB_KEYWORDS", "").strip(),
        darkweb_max_results=_read_int(env, "DARKWEB_MAX_RESULTS", 30),
        tor_socks_proxy=env.get("TOR_SOCKS_PROXY", "").strip(),
        alert_failed_runs_threshold=_read_int(env, "ALERT_FAILED_RUNS_THRESHOLD", 1),
        alert_unclassified_threshold=_read_int(env, "ALERT_UNCLASSIFIED_THRESHOLD", 1000),
        alert_dead_letter_threshold=_read_int(env, "ALERT_DEAD_LETTER_THRESHOLD", 50),
        alert_webhook_url=env.get("ALERT_WEBHOOK_URL", "").strip(),
        alert_output_path=alert_output_path,
        monitoring_output_path=monitoring_output_path,
        smtp_host=env.get("SMTP_HOST", "").strip(),
        smtp_port=_read_int(env, "SMTP_PORT", 587),
        smtp_user=env.get("SMTP_USER", "").strip(),
        smtp_password=env.get("SMTP_PASSWORD", "").strip(),
        alert_email_to=env.get("ALERT_EMAIL_TO", "").strip(),
        rate_limit_per_minute=_read_int(env, "RATE_LIMIT_PER_MINUTE", 60),
        auth_rate_limit_failures=_read_int(env, "AUTH_RATE_LIMIT_FAILURES", 10),
        auth_rate_limit_window_seconds=_read_int(env, "AUTH_RATE_LIMIT_WINDOW_SECONDS", 60),
        auth_rate_limit_retry_after_seconds=_read_int(env, "AUTH_RATE_LIMIT_RETRY_AFTER_SECONDS", 60),
        cors_origins=env.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:8000").strip(),
        otel_exporter_otlp_endpoint=env.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip(),
        otel_service_name=env.get("OTEL_SERVICE_NAME", "narrative-os").strip(),
        db_pool_min_size=_read_int(env, "DB_POOL_MIN_SIZE", 2),
        db_pool_max_size=_read_int(env, "DB_POOL_MAX_SIZE", 10),
        data_retention_days=_read_int(env, "DATA_RETENTION_DAYS", 90),
        audit_retention_days=_read_int(env, "AUDIT_RETENTION_DAYS", 365),
        dashboard_totp_secret=env.get("DASHBOARD_TOTP_SECRET", "").strip(),
        narrative_context=env.get("NARRATIVE_CONTEXT", "India").strip() or "India",
        approval_max_edit_cycles=_read_int(env, "APPROVAL_MAX_EDIT_CYCLES", 3),
        semantic_drift_neutral_pct_ceiling=_read_float(env, "SEMANTIC_DRIFT_NEUTRAL_PCT_CEILING", 0.90),
        semantic_drift_low_risk_pct_ceiling=_read_float(env, "SEMANTIC_DRIFT_LOW_RISK_PCT_CEILING", 0.90),
    )


def validate_runtime_config(
    *,
    require_openrouter: bool = False,
    require_dashboard_credentials: bool = True,
) -> AppSettings:
    settings = get_settings()

    try:
        RuntimeConfigModel.model_validate(asdict(settings))
    except ValidationError as exc:
        error_text = str(exc).replace("app_env", "APP_ENV").replace(
            "database_backend",
            "DATABASE_BACKEND",
        ).replace("queue_backend", "QUEUE_BACKEND")
        raise RuntimeError(error_text) from exc

    if require_openrouter and _is_placeholder_secret(settings.openrouter_api_key):
        raise RuntimeError(
            "OPENROUTER_API_KEY is required for the full pipeline. "
            "Copy .env.example to .env and set the value before running."
        )

    if settings.app_env == "prod" and settings.embedding_fallback_mode == "hash":
        raise RuntimeError(
            "EMBEDDING_FALLBACK_MODE=hash is not allowed for APP_ENV=prod. "
            "Use a real embedding model path or enable a reachable model source."
        )

    if settings.database_backend == "postgres" and not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is required when DATABASE_BACKEND=postgres."
        )

    if settings.queue_backend == "redis" and not settings.queue_redis_url:
        raise RuntimeError("QUEUE_REDIS_URL is required when QUEUE_BACKEND=redis.")

    if settings.db_statement_timeout_ms <= 0:
        raise RuntimeError("DB_STATEMENT_TIMEOUT_MS must be greater than zero.")

    if (
        require_dashboard_credentials
        and settings.app_env in {"dev", "prod"}
        and _is_placeholder_secret(settings.dashboard_password)
    ):
        raise RuntimeError(
            "DASHBOARD_PASSWORD is required for APP_ENV=dev/prod."
        )

    if (
        require_dashboard_credentials
        and settings.app_env in {"dev", "prod"}
        and not settings.dashboard_username
    ):
        raise RuntimeError("DASHBOARD_USERNAME is required for APP_ENV=dev/prod.")

    if (
        require_dashboard_credentials
        and settings.app_env in {"dev", "prod"}
        and _is_placeholder_secret(settings.dashboard_username)
    ):
        raise RuntimeError("DASHBOARD_USERNAME is required for APP_ENV=dev/prod.")

    if settings.dashboard_session_ttl_minutes <= 0:
        raise RuntimeError("DASHBOARD_SESSION_TTL_MINUTES must be greater than zero.")

    if settings.llm_prompt_max_chars <= 0:
        raise RuntimeError("LLM_PROMPT_MAX_CHARS must be greater than zero.")

    if settings.auth_rate_limit_failures <= 0:
        raise RuntimeError("AUTH_RATE_LIMIT_FAILURES must be greater than zero.")

    if settings.auth_rate_limit_window_seconds <= 0:
        raise RuntimeError("AUTH_RATE_LIMIT_WINDOW_SECONDS must be greater than zero.")

    if settings.auth_rate_limit_retry_after_seconds <= 0:
        raise RuntimeError("AUTH_RATE_LIMIT_RETRY_AFTER_SECONDS must be greater than zero.")

    if settings.approval_max_edit_cycles <= 0:
        raise RuntimeError("APPROVAL_MAX_EDIT_CYCLES must be greater than zero.")

    if not 0.0 <= settings.semantic_drift_neutral_pct_ceiling <= 1.0:
        raise RuntimeError("SEMANTIC_DRIFT_NEUTRAL_PCT_CEILING must be between 0.0 and 1.0.")

    if not 0.0 <= settings.semantic_drift_low_risk_pct_ceiling <= 1.0:
        raise RuntimeError("SEMANTIC_DRIFT_LOW_RISK_PCT_CEILING must be between 0.0 and 1.0.")

    # Risky-but-allowed combinations — warn, do not raise.
    if settings.app_env == "prod":
        multi_tenant_active = os.environ.get("MULTI_TENANT", "false").strip().lower() == "true"
        if not multi_tenant_active:
            _settings_logger.warning(
                "MULTI_TENANT=false in APP_ENV=prod. All data is readable by any "
                "authenticated caller. Set MULTI_TENANT=true before serving multiple clients."
            )
        if "*" in {origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()}:
            _settings_logger.warning(
                "CORS_ORIGINS includes '*' in APP_ENV=prod. Restrict origins before exposing the API."
            )
        if _is_placeholder_secret(settings.api_admin_key):
            _settings_logger.warning(
                "API_ADMIN_KEY is unset or placeholder in APP_ENV=prod. "
                "Admin endpoints are accessible via dashboard credentials only."
            )

    if settings.app_env != "local" and settings.narrative_context == "India":
        _settings_logger.warning(
            "NARRATIVE_CONTEXT is using the default 'India'. Set an explicit context for non-local deployments."
        )

    settings.log_dir.mkdir(parents=True, exist_ok=True)
    settings.alert_output_path.parent.mkdir(parents=True, exist_ok=True)
    settings.monitoring_output_path.parent.mkdir(parents=True, exist_ok=True)
    return settings


def _is_placeholder_secret(value: str) -> bool:
    return value.strip().lower() in PLACEHOLDER_SECRET_VALUES
