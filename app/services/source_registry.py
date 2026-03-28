import os
from typing import Any, Dict, List

import yaml

from app.config.settings import PLACEHOLDER_SECRET_VALUES, get_settings
from app.services.logger import get_logger


logger = get_logger("source_registry")

SOURCE_METADATA: Dict[str, Dict[str, Any]] = {
    "reddit": {
        "display_name": "Reddit",
        "category": "social",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 15,
        "freshness_sla_minutes": 60,
        "owner": "OSINT Collection",
        "compliance_notes": "Publicly accessible community content; monitor platform terms and local storage rules.",
        "required_env_vars": [],
        "primary_operator_value": "community discourse and topic emergence",
    },
    "rss": {
        "display_name": "RSS / Atom",
        "category": "news",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 30,
        "freshness_sla_minutes": 120,
        "owner": "Media Intelligence",
        "compliance_notes": "Public feed ingestion; downstream redistribution depends on publisher rights.",
        "required_env_vars": [],
        "primary_operator_value": "broad media scanning and niche sources",
    },
    "hackernews": {
        "display_name": "Hacker News",
        "category": "forum",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 30,
        "freshness_sla_minutes": 120,
        "owner": "OSINT Collection",
        "compliance_notes": "Public community content with low expectation of restricted handling.",
        "required_env_vars": [],
        "primary_operator_value": "technology-community discourse tracking",
    },
    "google_news": {
        "display_name": "Google News",
        "category": "news",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 30,
        "freshness_sla_minutes": 120,
        "owner": "Media Intelligence",
        "compliance_notes": "Aggregated public headlines; retain source URLs for attribution.",
        "required_env_vars": [],
        "primary_operator_value": "headline aggregation and coverage shifts",
    },
    "wikipedia_events": {
        "display_name": "Wikipedia Events",
        "category": "events",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "batch",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 360,
        "freshness_sla_minutes": 1440,
        "owner": "Knowledge & Context",
        "compliance_notes": "Public reference content; suitable for context enrichment and chronology support.",
        "required_env_vars": [],
        "primary_operator_value": "calendar and event context enrichment",
    },
    "finance_news": {
        "display_name": "Finance News",
        "category": "news",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 30,
        "freshness_sla_minutes": 120,
        "owner": "Media Intelligence",
        "compliance_notes": "Public financial reporting requires careful downstream republication controls.",
        "required_env_vars": [],
        "primary_operator_value": "market-sensitive narrative tracking",
    },
    "gdelt": {
        "display_name": "GDELT",
        "category": "news_intelligence",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector_chain",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "broad",
        "default_refresh_interval_minutes": 30,
        "freshness_sla_minutes": 120,
        "owner": "Media Intelligence",
        "compliance_notes": "Public event feed; verify contractual usage before commercial redistribution.",
        "required_env_vars": [],
        "primary_operator_value": "global event and media correlation",
    },
    "trends": {
        "display_name": "Search Trends",
        "category": "trend_signal",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 60,
        "freshness_sla_minutes": 180,
        "owner": "Signals & Trends",
        "compliance_notes": "Aggregated trend signals only; avoid representing data as individual user behavior.",
        "required_env_vars": [],
        "primary_operator_value": "attention spikes and search behavior",
    },
    "wikidata": {
        "display_name": "Wikidata",
        "category": "knowledge",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "batch",
        "historical_access": "broad",
        "default_refresh_interval_minutes": 720,
        "freshness_sla_minutes": 2880,
        "owner": "Knowledge & Context",
        "compliance_notes": "Open knowledge graph source appropriate for entity enrichment.",
        "required_env_vars": [],
        "primary_operator_value": "knowledge enrichment and entity context",
    },
    "news": {
        "display_name": "News API",
        "category": "news",
        "access_type": "api_key",
        "status": "supported",
        "collection_method": "collector_chain",
        "compliance_tier": "licensed_api",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "moderate",
        "default_refresh_interval_minutes": 15,
        "freshness_sla_minutes": 60,
        "owner": "Media Intelligence",
        "compliance_notes": "Licensed API; usage and storage constrained by vendor terms.",
        "required_env_vars": ["NEWSAPI_KEY"],
        "primary_operator_value": "licensed article retrieval",
    },
    "mediastack": {
        "display_name": "Mediastack",
        "category": "news",
        "access_type": "api_key",
        "status": "supported",
        "collection_method": "collector_chain",
        "compliance_tier": "licensed_api",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "moderate",
        "default_refresh_interval_minutes": 15,
        "freshness_sla_minutes": 60,
        "owner": "Media Intelligence",
        "compliance_notes": "Licensed API; monitor quota and contractual redistribution permissions.",
        "required_env_vars": ["MEDIASTACK_KEY"],
        "primary_operator_value": "licensed media coverage expansion",
    },
    "twitter": {
        "display_name": "Twitter / X",
        "category": "social",
        "access_type": "api_key",
        "status": "supported",
        "collection_method": "collector_chain",
        "compliance_tier": "platform_api",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "moderate",
        "default_refresh_interval_minutes": 10,
        "freshness_sla_minutes": 45,
        "owner": "Social Intelligence",
        "compliance_notes": "Platform API access; retention and republishing should follow platform policy.",
        "required_env_vars": ["TWITTER_BEARER_TOKEN"],
        "primary_operator_value": "high-velocity narrative spread",
    },
    "xscraper": {
        "display_name": "X Scraper (Playwright)",
        "category": "social",
        "access_type": "cookie_session",
        "status": "experimental",
        "collection_method": "collector",
        "compliance_tier": "browser_session",
        "maturity": "pilot",
        "monitoring_profile": "targeted",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 20,
        "freshness_sla_minutes": 90,
        "owner": "Social Intelligence",
        "compliance_notes": "Session-cookie browser collection requires controlled operator authorization and careful handling of platform terms.",
        "required_env_vars": ["XSCRAPER_AUTH_TOKEN", "XSCRAPER_CT0_VALUE"],
        "primary_operator_value": "live search scraping when API and library routes are insufficient",
    },
    "fourchan": {
        "display_name": "4chan",
        "category": "forum",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 20,
        "freshness_sla_minutes": 90,
        "owner": "Fringe Platforms",
        "compliance_notes": "Public forum content with elevated safety review for extremist or harmful material.",
        "required_env_vars": [],
        "primary_operator_value": "fringe forum monitoring",
    },
    "wayback": {
        "display_name": "Wayback / Internet Archive",
        "category": "archive",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "batch",
        "historical_access": "broad",
        "default_refresh_interval_minutes": 720,
        "freshness_sla_minutes": 2880,
        "owner": "Archive Intelligence",
        "compliance_notes": "Archive retrieval only; use for historical reference and evidentiary snapshots.",
        "required_env_vars": [],
        "primary_operator_value": "historical web snapshots",
    },
    "pastebin": {
        "display_name": "Pastebin",
        "category": "paste",
        "access_type": "api_key",
        "status": "experimental",
        "collection_method": "collector",
        "compliance_tier": "licensed_api",
        "maturity": "pilot",
        "monitoring_profile": "continuous",
        "historical_access": "limited",
        "default_refresh_interval_minutes": 60,
        "freshness_sla_minutes": 240,
        "owner": "Risk & Leaks",
        "compliance_notes": "Licensed access with elevated review for leak or sensitive material handling.",
        "required_env_vars": ["PASTEBIN_API_KEY"],
        "primary_operator_value": "paste-site leak and chatter tracking",
    },
    "commoncrawl": {
        "display_name": "Common Crawl",
        "category": "archive",
        "access_type": "public",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "public_web",
        "maturity": "production",
        "monitoring_profile": "batch",
        "historical_access": "broad",
        "default_refresh_interval_minutes": 720,
        "freshness_sla_minutes": 2880,
        "owner": "Archive Intelligence",
        "compliance_notes": "Large-scale archive source; use for historical discovery, not live claims.",
        "required_env_vars": [],
        "primary_operator_value": "large-scale web archive retrieval",
    },
    "darkweb": {
        "display_name": "Dark Web",
        "category": "restricted",
        "access_type": "controlled",
        "status": "experimental",
        "collection_method": "collector",
        "compliance_tier": "restricted_review",
        "maturity": "pilot",
        "monitoring_profile": "controlled",
        "historical_access": "variable",
        "default_refresh_interval_minutes": 180,
        "freshness_sla_minutes": 720,
        "owner": "Restricted Collection",
        "compliance_notes": "Restricted collection path; requires legal, safety, and mission review before use.",
        "required_env_vars": ["DARKWEB_ENABLED"],
        "primary_operator_value": "high-risk enclave monitoring",
    },
    "snscrape": {
        "display_name": "snscrape",
        "category": "social_fallback",
        "access_type": "controlled",
        "status": "experimental",
        "collection_method": "collector",
        "compliance_tier": "restricted_review",
        "maturity": "pilot",
        "monitoring_profile": "controlled",
        "historical_access": "variable",
        "default_refresh_interval_minutes": 180,
        "freshness_sla_minutes": 720,
        "owner": "Restricted Collection",
        "compliance_notes": "Fallback collection path requiring explicit review before production use.",
        "required_env_vars": ["SNSCRAPE_ENABLED"],
        "primary_operator_value": "fallback social collection",
    },
    "twscrape": {
        "display_name": "Twitter / X (twscrape)",
        "category": "social",
        "access_type": "account_auth",
        "status": "supported",
        "collection_method": "collector",
        "compliance_tier": "platform_api",
        "maturity": "production",
        "monitoring_profile": "continuous",
        "historical_access": "moderate",
        "default_refresh_interval_minutes": 15,
        "freshness_sla_minutes": 45,
        "owner": "Social Intelligence",
        "compliance_notes": "Uses real account session via internal Twitter API. Follow platform ToS for data use.",
        "required_env_vars": ["TWSCRAPE_USERNAME", "TWSCRAPE_PASSWORD", "TWSCRAPE_EMAIL"],
        "primary_operator_value": "high-velocity Twitter narrative detection",
    },
}

DEFAULT_METADATA: Dict[str, Any] = {
    "display_name": None,
    "category": "unknown",
    "access_type": "unknown",
    "status": "supported",
    "collection_method": "collector",
    "compliance_tier": "review_required",
    "maturity": "emerging",
    "monitoring_profile": "review_required",
    "historical_access": "unknown",
    "default_refresh_interval_minutes": None,
    "freshness_sla_minutes": None,
    "owner": "Unassigned",
    "compliance_notes": "Operator review required before use in production or public claims.",
    "required_env_vars": [],
    "primary_operator_value": "general source coverage",
}


def get_sources(include_disabled: bool = False) -> List[Dict[str, Any]]:
    sources = []
    for name, config in _load_source_config().items():
        source_record = _build_source_record(name, config)
        if source_record["enabled"] or include_disabled:
            sources.append(source_record)
    logger.info(
        "Loaded %s sources from registry (%s enabled)",
        len(sources),
        sum(1 for source in sources if source["enabled"]),
    )
    return sources


def get_source_summary() -> Dict[str, Any]:
    sources = get_sources(include_disabled=True)
    enabled_sources = [source for source in sources if source["enabled"]]
    ready_sources = [source for source in enabled_sources if source["readiness"] == "ready"]

    by_category: Dict[str, int] = {}
    by_maturity: Dict[str, int] = {}
    by_compliance_tier: Dict[str, int] = {}
    by_status: Dict[str, int] = {}
    for source in sources:
        by_category[source["category"]] = by_category.get(source["category"], 0) + 1
        by_maturity[source["maturity"]] = by_maturity.get(source["maturity"], 0) + 1
        by_compliance_tier[source["compliance_tier"]] = (
            by_compliance_tier.get(source["compliance_tier"], 0) + 1
        )
        by_status[source["status"]] = by_status.get(source["status"], 0) + 1

    return {
        "total_sources": len(sources),
        "enabled_sources": len(enabled_sources),
        "ready_sources": len(ready_sources),
        "credential_blocked_sources": sum(
            1 for source in enabled_sources if source["readiness"] == "credential_blocked"
        ),
        "restricted_sources": sum(
            1 for source in sources if source["compliance_tier"] == "restricted_review"
        ),
        "status": by_status,
        "supported_sources": by_status.get("supported", 0),
        "experimental_sources": by_status.get("experimental", 0),
        "planned_sources": by_status.get("planned", 0),
        "categories": by_category,
        "maturity": by_maturity,
        "compliance_tiers": by_compliance_tier,
    }


def _load_source_config() -> Dict[str, Dict[str, Any]]:
    path = os.path.join(os.path.dirname(__file__), "../config/sources.yaml")
    with open(path, "r", encoding="utf-8") as file_handle:
        data = yaml.safe_load(file_handle) or {}
    return data.get("sources", {})


def _build_source_record(name: str, config: Dict[str, Any]) -> Dict[str, Any]:
    metadata = {**DEFAULT_METADATA, **SOURCE_METADATA.get(name, {})}
    display_name = metadata["display_name"] or name.replace("_", " ").title()
    required_env_vars = list(metadata.get("required_env_vars", []))
    configured_env_vars = [
        env_var for env_var in required_env_vars if _env_var_configured(env_var)
    ]
    enabled = bool(config.get("enabled", False))
    loadable = enabled and metadata["collection_method"] == "collector" and _collector_module_declared(name)

    if not enabled:
        readiness = "disabled"
    elif required_env_vars and len(configured_env_vars) != len(required_env_vars):
        readiness = "credential_blocked"
    else:
        readiness = "ready"

    return {
        "name": name,
        "collector": name,
        "display_name": display_name,
        "category": metadata["category"],
        "access_type": metadata["access_type"],
        "status": metadata["status"],
        "collection_method": metadata["collection_method"],
        "compliance_tier": metadata["compliance_tier"],
        "maturity": metadata["maturity"],
        "monitoring_profile": metadata["monitoring_profile"],
        "historical_access": metadata["historical_access"],
        "default_refresh_interval_minutes": metadata["default_refresh_interval_minutes"],
        "freshness_sla_minutes": metadata["freshness_sla_minutes"],
        "owner": metadata["owner"],
        "compliance_notes": metadata["compliance_notes"],
        "primary_operator_value": metadata["primary_operator_value"],
        "required_env_vars": required_env_vars,
        "configured_env_vars": configured_env_vars,
        "enabled": enabled,
        "configured": len(configured_env_vars) == len(required_env_vars),
        "readiness": readiness,
        "loadable_hint": loadable,
    }


def _env_var_configured(name: str) -> bool:
    settings = get_settings()
    attr_name = name.lower()
    if hasattr(settings, attr_name):
        value = getattr(settings, attr_name)
    else:
        value = os.environ.get(name, "")

    normalized = str(value or "").strip().lower()
    return bool(normalized) and normalized not in PLACEHOLDER_SECRET_VALUES


def _collector_module_declared(name: str) -> bool:
    collectors_dir = os.path.join(os.path.dirname(__file__), "../collectors")
    collector_path = os.path.join(collectors_dir, f"{name}_collector.py")
    return os.path.exists(collector_path)
