from __future__ import annotations

from typing import Any, Dict, List

from app.config.settings import get_settings
from app.services.claims_registry import get_claims_registry
from app.services.runtime_capabilities import get_runtime_capabilities
from app.storage.audit_repository import get_audit_summary
from app.storage.run_history_repository import get_run_summary
from app.workers.retention_worker import run_retention_purge


def get_trust_scorecards() -> Dict[str, Any]:
    capabilities = get_runtime_capabilities()
    claims = get_claims_registry()
    audit_summary = get_audit_summary(hours=24)
    run_summary = get_run_summary(hours=24)
    settings = get_settings()
    retention_preview = _safe_retention_preview()

    scorecards = [
        _ingestion_scorecard(capabilities, run_summary),
        _deployment_scorecard(capabilities),
        _governance_scorecard(audit_summary, claims),
        _retention_scorecard(settings, retention_preview),
        _claims_scorecard(claims),
    ]
    return {
        "summary": {
            "workflow_count": len(scorecards),
            "healthy": sum(1 for card in scorecards if card["status"] == "healthy"),
            "degraded": sum(1 for card in scorecards if card["status"] == "degraded"),
            "blocked": sum(1 for card in scorecards if card["status"] == "blocked"),
        },
        "scorecards": scorecards,
    }


def get_retention_governance_status() -> Dict[str, Any]:
    settings = get_settings()
    preview = _safe_retention_preview()
    return {
        "data_retention_days": settings.data_retention_days,
        "audit_retention_days": settings.audit_retention_days,
        "preview": preview,
    }


def _ingestion_scorecard(capabilities: Dict[str, Any], run_summary: Dict[str, Any]) -> Dict[str, Any]:
    summary = capabilities.get("catalog_summary", {})
    total = max(1, int(summary.get("enabled_sources", 0) or 0))
    ready = int(summary.get("ready_sources", 0) or 0)
    success_rate = round((ready / total) * 100, 1)
    failed_runs = int(run_summary.get("failed_runs", 0) or 0)
    status = "healthy"
    if ready == 0:
        status = "blocked"
    elif failed_runs > 0 or ready < total:
        status = "degraded"
    return {
        "workflow": "source_ingestion",
        "title": "Source Ingestion Trust",
        "status": status,
        "trust_score": success_rate,
        "highlights": [
            f"{ready}/{total} enabled sources currently ready",
            f"{run_summary.get('total_runs', 0)} collector runs observed in the last 24h",
            f"{failed_runs} collector failures observed in the last 24h",
        ],
    }


def _deployment_scorecard(capabilities: Dict[str, Any]) -> Dict[str, Any]:
    summary = capabilities.get("catalog_summary", {})
    total = max(1, int(summary.get("deployment_channels_total", 0) or 0))
    ready = int(summary.get("deployment_channels_ready", 0) or 0)
    score = round((ready / total) * 100, 1)
    status = "healthy"
    if ready == 0:
        status = "blocked"
    elif ready < total:
        status = "degraded"
    return {
        "workflow": "deployment_and_response",
        "title": "Deployment Governance Trust",
        "status": status,
        "trust_score": score,
        "highlights": [
            f"{ready}/{total} deployment channels are currently ready",
            "Per-channel validation, preflight, and delivery proof are available",
            "Deployment actions are audit logged and policy checked",
        ],
    }


def _governance_scorecard(audit_summary: Dict[str, Any], claims: Dict[str, Any]) -> Dict[str, Any]:
    total_events = int(audit_summary.get("total_events", 0) or 0)
    denied_events = int(audit_summary.get("denied_events", 0) or 0)
    claim_summary = claims.get("summary", {})
    risky_claims = int(claim_summary.get("do_not_claim", 0) or 0)
    score = max(0.0, 100.0 - min(60.0, denied_events * 5.0) - min(20.0, risky_claims * 2.0))
    status = "healthy" if denied_events == 0 else "degraded"
    return {
        "workflow": "governance_and_audit",
        "title": "Governance and Audit Trust",
        "status": status,
        "trust_score": round(score, 1),
        "highlights": [
            f"{total_events} audit events recorded in the last 24h",
            f"{denied_events} denied actions recorded in the last 24h",
            f"{claim_summary.get('can_claim_now', 0)} claims currently approved for public use",
        ],
    }


def _retention_scorecard(settings, preview: List[Dict[str, Any]]) -> Dict[str, Any]:
    preview_rows = [row for row in preview if row.get("status") == "dry_run"]
    previewable = len(preview_rows)
    score = 100.0 if previewable else 60.0
    status = "healthy" if previewable else "degraded"
    return {
        "workflow": "retention_and_deletion",
        "title": "Retention and Deletion Trust",
        "status": status,
        "trust_score": score,
        "highlights": [
            f"Data retention window: {settings.data_retention_days} days",
            f"Audit retention window: {settings.audit_retention_days} days",
            f"{previewable} retention classes can be previewed before deletion",
        ],
    }


def _claims_scorecard(claims: Dict[str, Any]) -> Dict[str, Any]:
    summary = claims.get("summary", {})
    total = max(1, int(summary.get("total_claims", 0) or 0))
    allowed = int(summary.get("can_claim_now", 0) or 0)
    score = round((allowed / total) * 100, 1)
    status = "healthy"
    if allowed == 0:
        status = "blocked"
    elif allowed < total:
        status = "degraded"
    return {
        "workflow": "claim_readiness",
        "title": "Claim Readiness Trust",
        "status": status,
        "trust_score": score,
        "highlights": [
            f"{allowed}/{total} tracked claims are currently approved for public use",
            f"{summary.get('can_claim_after_validation', 0)} claims require further validation",
            f"{summary.get('do_not_claim', 0)} claims remain blocked from public use",
        ],
    }


def _safe_retention_preview() -> List[Dict[str, Any]]:
    try:
        return run_retention_purge(dry_run=True)
    except Exception:
        return []
