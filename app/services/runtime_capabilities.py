import os
from typing import Any, Dict, List

from app.config.settings import PLACEHOLDER_SECRET_VALUES, get_settings
from app.deployment.deployment_engine import DeploymentEngine
from app.services.claims_registry import get_claims_registry
from app.services.collector_loader import load_collector
from app.services.source_registry import get_source_summary, get_sources
from app.services.source_reliability import get_all_reliability
from app.services.tenant_context import is_multi_tenant_enabled
from app.storage.run_history_repository import get_collector_health_summary


CHANNEL_METADATA: Dict[str, Dict[str, Any]] = {
    "logfile": {
        "delivery_mode": "audit_fallback",
        "maturity": "production",
        "governance_tier": "internal_audit",
        "primary_use_case": "baseline audit and offline verification",
        "compliance_notes": "Internal audit sink; no public channel exposure.",
        "required_env_vars": [],
    },
    "webhook": {
        "delivery_mode": "api_push",
        "maturity": "production",
        "governance_tier": "integrated_endpoint",
        "primary_use_case": "custom downstream integrations",
        "compliance_notes": "Operator-managed endpoint; verify downstream data handling and message ownership.",
        "required_env_vars": ["DEPLOY_WEBHOOK_URL"],
    },
    "twitter": {
        "delivery_mode": "social_publish",
        "maturity": "production",
        "governance_tier": "platform_api",
        "primary_use_case": "public social response deployment",
        "compliance_notes": "Publishing subject to platform terms, rate limits, and account governance.",
        "required_env_vars": [
            "TWITTER_API_KEY",
            "TWITTER_API_SECRET",
            "TWITTER_ACCESS_TOKEN",
            "TWITTER_ACCESS_TOKEN_SECRET",
        ],
    },
    "reddit": {
        "delivery_mode": "community_publish",
        "maturity": "production",
        "governance_tier": "platform_api",
        "primary_use_case": "community response participation",
        "compliance_notes": "Community posting must respect subreddit rules and platform moderation policy.",
        "required_env_vars": [
            "REDDIT_CLIENT_ID",
            "REDDIT_CLIENT_SECRET",
            "REDDIT_USERNAME",
            "REDDIT_PASSWORD",
            "REDDIT_SUBREDDITS",
        ],
    },
}


def get_runtime_capabilities() -> dict:
    settings = get_settings()
    sources = get_sources(include_disabled=True)
    engine = DeploymentEngine()
    reliability_by_source = {
        row["source"]: row
        for row in get_all_reliability(limit=max(100, len(sources) * 2))
    }
    collector_health = get_collector_health_summary(hours=24)

    collectors = [
        _build_collector_record(
            source,
            reliability=reliability_by_source.get(source["name"]),
            health=collector_health.get(source["name"]),
        )
        for source in sources
    ]
    deployment_channels = [_build_channel_record(adapter) for adapter in engine._channels]

    ready_collectors = [
        collector for collector in collectors if collector["enabled"] and collector["loadable"]
    ]
    ready_channels = [channel for channel in deployment_channels if channel["ready"]]

    return {
        "app_env": settings.app_env,
        "database_backend": settings.database_backend,
        "queue_backend": settings.queue_backend,
        "multi_tenant": is_multi_tenant_enabled(),
        "models": {
            "embedding_model": settings.embedding_model_name,
            "embedding_offline": settings.embedding_offline,
            "llm_provider": "openrouter" if _configured(settings.openrouter_api_key) else "disabled",
        },
        "catalog_summary": {
            **get_source_summary(),
            "deployment_channels_total": len(deployment_channels),
            "deployment_channels_ready": len(ready_channels),
            "collectors_enabled": sum(1 for collector in collectors if collector["enabled"]),
            "collectors_loadable": len(ready_collectors),
        },
        "claims_summary": get_claims_registry()["summary"],
        "collectors": collectors,
        "deployment_channels": deployment_channels,
    }


def _build_collector_record(
    source: Dict[str, Any],
    *,
    reliability: Dict[str, Any] | None,
    health: Dict[str, Any] | None,
) -> Dict[str, Any]:
    collector_impl = load_collector(source["collector"]) if source["enabled"] else None
    loadable = collector_impl is not None or source["collection_method"] == "collector_chain"
    reliability = reliability or {}
    health = health or {}
    operational_state = _collector_operational_state(source, loadable, health)
    return {
        "name": source["name"],
        "display_name": source["display_name"],
        "category": source["category"],
        "status": source["status"],
        "maturity": source["maturity"],
        "enabled": source["enabled"],
        "configured": source["configured"],
        "readiness": source["readiness"],
        "access_type": source["access_type"],
        "collection_method": source["collection_method"],
        "monitoring_profile": source["monitoring_profile"],
        "historical_access": source["historical_access"],
        "default_refresh_interval_minutes": source["default_refresh_interval_minutes"],
        "freshness_sla_minutes": source["freshness_sla_minutes"],
        "owner": source["owner"],
        "compliance_notes": source["compliance_notes"],
        "compliance_tier": source["compliance_tier"],
        "required_env_vars": source["required_env_vars"],
        "configured_env_vars": source["configured_env_vars"],
        "primary_operator_value": source["primary_operator_value"],
        "loadable": loadable,
        "operational_state": operational_state,
        "scorecard": {
            "window_hours": health.get("window_hours", 24),
            "total_runs": health.get("total_runs", 0),
            "failed_runs": health.get("failed_runs", 0),
            "successful_runs": health.get("successful_runs", 0),
            "success_rate": health.get("success_rate"),
            "last_finished_at": health.get("last_finished_at"),
            "last_success_at": health.get("last_success_at"),
            "last_failure_at": health.get("last_failure_at"),
            "reliability_score": reliability.get("reliability_score"),
            "reliability_tier": reliability.get("reliability_tier"),
            "published_events": reliability.get("total_published", 0),
        },
    }


def _build_channel_record(adapter) -> Dict[str, Any]:
    metadata = CHANNEL_METADATA.get(adapter.channel_id, {})
    ready = adapter.can_publish()
    required_env_vars = list(metadata.get("required_env_vars", []))
    configured_env_vars = [name for name in required_env_vars if _configured_env_var(name)]
    validation = _channel_validation_state(required_env_vars, configured_env_vars, ready)
    return {
        "channel_id": adapter.channel_id,
        "channel_name": adapter.channel_name,
        "ready": ready,
        "maturity": metadata.get("maturity", "production"),
        "delivery_mode": metadata.get("delivery_mode", "custom"),
        "governance_tier": metadata.get("governance_tier", "review_required"),
        "primary_use_case": metadata.get("primary_use_case", "response deployment"),
        "compliance_notes": metadata.get("compliance_notes", "Operator review required before public deployment."),
        "rate_limit_rpm": getattr(adapter, "rate_limit_rpm", 0),
        "readiness": validation["readiness"],
        "required_env_vars": required_env_vars,
        "configured_env_vars": configured_env_vars,
        "validation": validation,
    }


def _configured(value: str) -> bool:
    normalized = (value or "").strip()
    return bool(normalized) and normalized.lower() not in PLACEHOLDER_SECRET_VALUES


def _configured_env_var(name: str) -> bool:
    settings = get_settings()
    attr_name = name.lower()
    if hasattr(settings, attr_name):
        return _configured(str(getattr(settings, attr_name) or ""))
    return _configured(os.environ.get(name, ""))


def _collector_operational_state(source: Dict[str, Any], loadable: bool, health: Dict[str, Any]) -> str:
    if not source["enabled"]:
        return "disabled"
    if source["readiness"] == "credential_blocked":
        return "credential_blocked"
    if not loadable:
        return "not_loadable"
    if health.get("failed_runs") and not health.get("successful_runs"):
        return "degraded"
    return "ready"


def _channel_validation_state(required_env_vars: List[str], configured_env_vars: List[str], ready: bool) -> Dict[str, Any]:
    missing_env_vars = [name for name in required_env_vars if name not in configured_env_vars]
    if ready:
        readiness = "ready"
        validation_status = "valid"
    elif missing_env_vars:
        readiness = "credential_blocked"
        validation_status = "missing_credentials"
    else:
        readiness = "configuration_review"
        validation_status = "review_required"
    return {
        "validation_status": validation_status,
        "missing_env_vars": missing_env_vars,
        "configured_count": len(configured_env_vars),
        "required_count": len(required_env_vars),
        "ready": ready,
        "readiness": readiness,
    }
