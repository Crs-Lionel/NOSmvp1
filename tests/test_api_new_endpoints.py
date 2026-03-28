"""Tests for new API endpoints: sources/health, sources/reliability, CIB, webhook."""

import importlib
import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


def _setup(monkeypatch, suffix: str):
    base_dir = Path("tests_artifacts") / f"api_new_{suffix}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")
    monkeypatch.setenv("API_VIEWER_KEY", "viewer-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.reset_connection()
    database_module.init_db()

    return TestClient(api_main.app)


def test_sources_health_returns_200(monkeypatch):
    client = _setup(monkeypatch, "src_health")
    resp = client.get("/api/v1/sources/health", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    data = resp.json()
    # Returns a dict of sources (may be empty if no reliability data yet)
    assert isinstance(data, dict)


def test_runtime_capabilities_returns_active_backends(monkeypatch):
    client = _setup(monkeypatch, "runtime_caps")
    resp = client.get("/api/v1/runtime/capabilities", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()["items"][0]
    assert payload["database_backend"] == "sqlite"
    assert payload["queue_backend"] == "memory"
    assert isinstance(payload["catalog_summary"], dict)
    assert payload["catalog_summary"]["total_sources"] >= payload["catalog_summary"]["enabled_sources"]
    assert payload["catalog_summary"]["deployment_channels_total"] >= payload["catalog_summary"]["deployment_channels_ready"]
    assert payload["catalog_summary"]["supported_sources"] >= payload["catalog_summary"]["experimental_sources"]
    assert isinstance(payload["claims_summary"], dict)
    assert isinstance(payload["collectors"], list)
    assert isinstance(payload["deployment_channels"], list)
    assert payload["collectors"], "expected collector inventory to be populated"
    assert payload["deployment_channels"], "expected deployment channel inventory to be populated"

    collector = payload["collectors"][0]
    assert "display_name" in collector
    assert "readiness" in collector
    assert "required_env_vars" in collector
    assert "primary_operator_value" in collector
    assert "default_refresh_interval_minutes" in collector
    assert "freshness_sla_minutes" in collector

    channel = payload["deployment_channels"][0]
    assert "delivery_mode" in channel
    assert "governance_tier" in channel
    assert "rate_limit_rpm" in channel
    assert "validation" in channel
    assert "required_env_vars" in channel


def test_runtime_claims_registry_returns_structured_claims(monkeypatch):
    client = _setup(monkeypatch, "runtime_claims")
    resp = client.get("/api/v1/runtime/claims", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()["items"][0]
    assert payload["summary"]["total_claims"] >= 1
    assert isinstance(payload["claims"], list)
    first = payload["claims"][0]
    assert "claim" in first
    assert "status" in first
    assert "evidence_owner" in first


def test_product_mission_templates_returns_packages(monkeypatch):
    client = _setup(monkeypatch, "mission_templates")
    resp = client.get("/api/v1/product/mission-templates", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "mission_templates" in payload
    assert "operating_packages" in payload
    assert payload["mission_templates"]


def test_product_demo_storyboards_returns_repeatable_demo_pack(monkeypatch):
    client = _setup(monkeypatch, "demo_storyboards")
    resp = client.get("/api/v1/product/demo-storyboards", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "summary" in payload
    assert "storyboards" in payload
    assert payload["storyboards"]
    assert any(item["storyboard"] == "Command story" for item in payload["storyboards"])


def test_product_proof_points_returns_evidence_summary(monkeypatch):
    client = _setup(monkeypatch, "proof_points")
    resp = client.get("/api/v1/product/proof-points", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "capability_proof" in payload
    assert "measurement_proof" in payload
    assert "claims_proof" in payload


def test_product_measurement_validation_returns_checks(monkeypatch):
    client = _setup(monkeypatch, "measurement_validation")
    resp = client.get("/api/v1/product/measurement-validation", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "internal_validation_active"
    assert payload["checks"]


def test_trust_scorecards_return_workflow_scores(monkeypatch):
    client = _setup(monkeypatch, "trust_scorecards")
    resp = client.get("/api/v1/trust/scorecards", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "summary" in payload
    assert "scorecards" in payload
    assert payload["scorecards"]
    assert any(card["workflow"] == "source_ingestion" for card in payload["scorecards"])


def test_governance_retention_returns_policy_and_preview(monkeypatch):
    client = _setup(monkeypatch, "governance_retention")
    resp = client.get("/api/v1/governance/retention", headers={"X-API-Key": "admin-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "data_retention_days" in payload
    assert "audit_retention_days" in payload
    assert isinstance(payload["preview"], list)


def test_source_catalog_returns_scorecard_inventory(monkeypatch):
    client = _setup(monkeypatch, "source_catalog")
    resp = client.get("/api/v1/sources/catalog", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "summary" in payload
    assert "sources" in payload
    assert isinstance(payload["sources"], list)
    assert payload["sources"], "expected at least one source in catalog"
    first = payload["sources"][0]
    assert "scorecard" in first
    assert "operational_state" in first
    assert "freshness_sla_minutes" in first
    assert "compliance_notes" in first


def test_response_catalog_returns_formats_and_strategies(monkeypatch):
    client = _setup(monkeypatch, "response_catalog")
    resp = client.get("/api/v1/responses/catalog", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "summary" in payload
    assert "formats" in payload
    assert "strategy_templates" in payload
    assert "tone_policy_profiles" in payload
    assert any(item["format_type"] == "briefing" for item in payload["formats"])
    assert any(item["format_type"] == "short_post" for item in payload["formats"])
    assert any(item["format_type"] == "statement" for item in payload["formats"])
    assert any(item["format_type"] == "faq_sheet" for item in payload["formats"])
    assert any(item["strategy_id"] == "rebuttal" for item in payload["strategy_templates"])


def test_deployment_channels_returns_validation_details(monkeypatch):
    client = _setup(monkeypatch, "deploy_channels")
    resp = client.get("/api/v1/deployment/channels", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    channels = resp.json()["channels"]
    assert isinstance(channels, list)
    assert channels, "expected deployment channels"
    first = channels[0]
    assert "validation" in first
    assert "required_env_vars" in first
    assert "configured_env_vars" in first
    assert "compliance_notes" in first


def test_admin_dsar_delete_returns_preview_report(monkeypatch):
    client = _setup(monkeypatch, "dsar_delete")
    resp = client.post(
        "/api/v1/admin/dsar/delete",
        headers={"X-API-Key": "admin-key"},
        json={
            "entity_ref": "@subject_handle",
            "analyst_id": "privacy-admin",
            "dry_run": True,
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["dry_run"] is True
    assert payload["entity_ref"] == "@subject_handle"
    assert "rows_deleted" in payload


def test_ui_command_and_system_summary_return_workspace_payloads(monkeypatch):
    client = _setup(monkeypatch, "ui_command_system")

    command = client.get("/api/ui/command/summary", headers={"X-API-Key": "viewer-key"})
    assert command.status_code == 200
    command_payload = command.json()
    assert command_payload["workspace"] == "command"
    assert "top_threats" in command_payload
    assert "pending_approvals" in command_payload
    assert "tenant" in command_payload

    system = client.get("/api/ui/system/summary", headers={"X-API-Key": "viewer-key"})
    assert system.status_code == 200
    system_payload = system.json()
    assert system_payload["workspace"] == "system"
    assert "runtime_capabilities" in system_payload
    assert "trust" in system_payload
    assert "collector_runs" in system_payload
    assert "workers" in system_payload


def test_ui_narrative_workspace_endpoints_return_clean_workspace_payloads(monkeypatch):
    client = _setup(monkeypatch, "ui_narrative_workspace")

    from app.services.investigation_workspace import add_annotation, create_snapshot
    from app.services.response_runs import create_response_run
    from app.services.tenant_context import DEFAULT_TENANT_ID, TenantScope
    from app.storage.content_repository import create_content_format
    from app.storage.narrative_ops_repository import (
        create_deployment_record,
        create_narrative_record,
        create_response_record,
    )

    label = json.dumps(
        {
            "narrative_title": "Border Pressure Narrative",
            "narrative_description": "Claims frame the border situation as an escalating pressure campaign.",
            "risk_level": "HIGH",
            "risk_factors": ["Cross-border amplification", "Escalatory framing"],
            "recommended_action": "counter",
            "political_actors": ["State Media Node"],
            "locations": ["India", "Kashmir"],
        }
    )

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=label,
            posts=["Escalation claim one", "Escalation claim two"],
            actors=["Actor Alpha"],
            risk_level="HIGH",
            velocity=1.5,
        )
        response_id = create_response_record(
            narrative_id=narrative_id,
            response_text="Counter message",
        )
        create_content_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="social_post",
            content="Critical asset awaiting approval",
            word_count=4,
            char_count=31,
            quality_score=0.92,
            factual_review_status="READY_FOR_REVIEW",
            strategy_id="rebuttal",
        )
        create_deployment_record(
            narrative_id=narrative_id,
            response_id=response_id,
            channel="x",
            deployment_status="logged",
        )
        add_annotation(narrative_id, "analyst-1", "Primary frame is escalatory.")
        create_snapshot(narrative_id, "analyst-1", "Opening snapshot")
        create_response_run(
            narrative_id,
            initiated_by="analyst-1",
            strategy_id="rebuttal",
            mission_type="conflict_escalation",
        )

    workspace = client.get(f"/api/ui/narratives/{narrative_id}/workspace", headers={"X-API-Key": "viewer-key"})
    assert workspace.status_code == 200
    workspace_payload = workspace.json()
    assert workspace_payload["narrative"]["title"] == "Border Pressure Narrative"
    assert workspace_payload["context"]["selectedNarrativeId"] == narrative_id

    investigation = client.get(
        f"/api/ui/narratives/{narrative_id}/investigation",
        headers={"X-API-Key": "viewer-key"},
    )
    assert investigation.status_code == 200
    investigation_payload = investigation.json()
    assert investigation_payload["workspace"] == "investigate"
    assert investigation_payload["graph"]["nodes"]
    assert investigation_payload["map"]["summary"]["location_count"] == 2

    respond = client.get(f"/api/ui/narratives/{narrative_id}/respond", headers={"X-API-Key": "viewer-key"})
    assert respond.status_code == 200
    respond_payload = respond.json()
    assert respond_payload["workspace"] == "respond"
    assert respond_payload["research_pack"]["narrative"]["title"] == "Border Pressure Narrative"
    assert respond_payload["response_runs"]
    assert respond_payload["approval_queue"]
    approval_item = respond_payload["approval_queue"][0]
    assert "policy_preview" in approval_item
    assert "blocking_rule_ids" in approval_item

    outcomes = client.get(f"/api/ui/narratives/{narrative_id}/outcomes", headers={"X-API-Key": "viewer-key"})
    assert outcomes.status_code == 200
    outcomes_payload = outcomes.json()
    assert outcomes_payload["workspace"] == "measure"
    assert "portfolio_effectiveness" in outcomes_payload

    case_history = client.get(
        f"/api/ui/narratives/{narrative_id}/case-history",
        headers={"X-API-Key": "viewer-key"},
    )
    assert case_history.status_code == 200
    case_payload = case_history.json()
    assert len(case_payload["annotations"]) == 1
    assert len(case_payload["snapshots"]) == 1

    admin = client.get("/api/ui/admin/tenant-summary", headers={"X-API-Key": "admin-key"})
    assert admin.status_code == 200
    admin_payload = admin.json()
    assert admin_payload["workspace"] == "admin"
    assert admin_payload["role_modes"]


def test_deployment_preflight_returns_readiness(monkeypatch):
    client = _setup(monkeypatch, "deploy_preflight")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.response.content_generator as content_module

    content_module = importlib.reload(content_module)
    with TenantScope("default"):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        content_module._persist_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="social_post",
            content="approved-ish",
            word_count=1,
            char_count=12,
            quality_score=0.9,
        )

    resp = client.get(
        f"/api/v1/deployment/preflight?narrative_id={narrative_id}&skip_approval_check=true",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["narrative_id"] == narrative_id
    assert "ready_channels" in payload
    assert "blockers" in payload
    assert "channel_fit" in payload


def test_deployment_outcome_ingest_updates_record(monkeypatch):
    client = _setup(monkeypatch, "deploy_outcome")

    from app.services.tenant_context import TenantScope
    from app.services.tenant_context import DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.storage.database as database_module

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        conn = database_module.get_connection()
        conn.execute(
            """
            INSERT INTO response_deployments
            (narrative_id, response_id, channel, deployment_status, created_at, tenant_id)
            VALUES (?, ?, ?, ?, datetime('now'), ?)
            """,
            (narrative_id, response_id, "webhook", "sent", DEFAULT_TENANT_ID),
        )
        conn.commit()
        deployment_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]

    resp = client.post(
        f"/api/v1/deployments/{deployment_id}/outcome",
        headers={"X-API-Key": "admin-key"},
        json={
            "reach_estimate": 500,
            "deployment_status": "delivered",
            "proof": {"engagements": 22, "source": "webhook_callback"},
            "analyst_id": "ops-admin",
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["deployment_id"] == deployment_id
    assert payload["reach_estimate"] == 500
    assert payload["deployment_status"] == "delivered"
    assert "lineage" in payload["proof_keys"]


def test_deployment_outcome_ingest_normalizes_channel_metrics(monkeypatch):
    client = _setup(monkeypatch, "deploy_outcome_metrics")

    from app.services.tenant_context import TenantScope
    from app.services.tenant_context import DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.storage.database as database_module
    import json as _json

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        conn = database_module.get_connection()
        conn.execute(
            """
            INSERT INTO response_deployments
            (narrative_id, response_id, channel, deployment_status, created_at, tenant_id)
            VALUES (?, ?, ?, ?, datetime('now'), ?)
            """,
            (narrative_id, response_id, "webhook", "sent", DEFAULT_TENANT_ID),
        )
        conn.commit()
        deployment_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]

    resp = client.post(
        f"/api/v1/deployments/{deployment_id}/outcome",
        headers={"X-API-Key": "admin-key"},
        json={
            "deployment_status": "delivered",
            "proof": {
                "views": 1250,
                "engagement_count": 44,
                "click_count": 12,
                "share_count": 5,
                "source": "adapter_callback",
            },
            "analyst_id": "ops-admin",
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["reach_estimate"] == 1250

    conn = database_module.get_connection()
    row = conn.execute(
        "SELECT delivery_proof_json FROM response_deployments WHERE id = ?",
        (deployment_id,),
    ).fetchone()
    proof = _json.loads(row["delivery_proof_json"])
    assert proof["normalized_metrics"]["reach_estimate"] == 1250
    assert proof["normalized_metrics"]["engagements"] == 44
    assert proof["normalized_metrics"]["clicks"] == 12
    assert proof["normalized_metrics"]["shares"] == 5


def test_response_asset_evaluation_endpoint_returns_grounding_summary(monkeypatch):
    client = _setup(monkeypatch, "response_eval")
    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.content_repository import create_content_format
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import json as _json

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        format_id = create_content_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="statement",
            content="This reduced incidents by 63%.",
            word_count=5,
            char_count=31,
            quality_score=0.9,
            generation_trace_json=_json.dumps({"source_grounding": {"post_sample_count": 0}}),
            factual_review_status="BLOCK_REVIEW",
            factual_review_notes="Needs evidence",
            strategy_id="rebuttal",
        )

    resp = client.get(
        f"/api/v1/responses/{format_id}/evaluation",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["format_id"] == format_id
    assert payload["grounding_count"] == 0
    assert payload["hallucination_risk"] == "HIGH"


def test_response_asset_evaluation_endpoint_can_include_model_verification(monkeypatch):
    client = _setup(monkeypatch, "response_eval_model_verification")

    from app.services.tenant_context import TenantScope
    from app.services.tenant_context import DEFAULT_TENANT_ID
    from app.storage.content_repository import create_content_format
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import json as _json

    monkeypatch.setattr(
        "app.services.response_evaluation.verify_response_asset_model",
        lambda **kwargs: {
            "available": True,
            "mode": "model_reviewed",
            "status": "OK",
            "verdict": "NEEDS_STRONGER_GROUNDING",
            "confidence": "HIGH",
            "rationale": "The response makes one unsupported numerical assertion.",
            "evidence_gap": "Needs one additional corroborating source.",
            "unsupported_claims": ["63% reduction"],
        },
    )

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        format_id = create_content_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="statement",
            content="This reduced incidents by 63%.",
            word_count=5,
            char_count=31,
            quality_score=0.9,
            generation_trace_json=_json.dumps({"source_grounding": {"post_sample_count": 1}}),
            factual_review_status="BLOCK_REVIEW",
            factual_review_notes="Needs evidence",
            strategy_id="rebuttal",
        )

    resp = client.get(
        f"/api/v1/responses/{format_id}/evaluation?include_model_verification=true",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["model_verification"]["available"] is True
    assert payload["model_verification"]["verdict"] == "NEEDS_STRONGER_GROUNDING"


def test_deployment_suspend_and_rollback_controls(monkeypatch):
    client = _setup(monkeypatch, "deploy_controls")

    from app.services.tenant_context import TenantScope
    from app.services.tenant_context import DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.storage.database as database_module

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        conn = database_module.get_connection()
        conn.execute(
            """
            INSERT INTO response_deployments
            (narrative_id, response_id, channel, deployment_status, created_at, tenant_id)
            VALUES (?, ?, ?, ?, datetime('now'), ?)
            """,
            (narrative_id, response_id, "webhook", "sent", DEFAULT_TENANT_ID),
        )
        conn.commit()
        deployment_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]

    suspend_resp = client.post(
        f"/api/v1/deployments/{deployment_id}/suspend",
        headers={"X-API-Key": "admin-key"},
        json={"analyst_id": "ops-admin", "reason": "pause further spread"},
    )
    assert suspend_resp.status_code == 200
    assert suspend_resp.json()["deployment_status"] == "suspended"

    rollback_resp = client.post(
        f"/api/v1/deployments/{deployment_id}/rollback",
        headers={"X-API-Key": "admin-key"},
        json={"analyst_id": "ops-admin", "reason": "request channel rollback"},
    )
    assert rollback_resp.status_code == 200
    assert rollback_resp.json()["deployment_status"] == "rollback_requested"


def test_priority_explanation_endpoint_returns_escalation(monkeypatch):
    client = _setup(monkeypatch, "priority_expl")
    resp = client.get("/api/v1/narratives/42/priority-explanation", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "escalation_policy" in payload
    assert "explanation" in payload


def test_prioritization_profiles_endpoint_returns_watchlists(monkeypatch):
    client = _setup(monkeypatch, "priority_profiles")
    resp = client.get("/api/v1/prioritization/profiles", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "profiles" in payload
    assert "mission_watchlists" in payload
    assert payload["mission_watchlists"]


def test_detection_readiness_returns_pipeline_and_metrics(monkeypatch):
    client = _setup(monkeypatch, "detection_readiness")
    resp = client.get("/api/v1/narratives/detection-readiness", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "pipeline_stages" in payload
    assert "metrics" in payload
    assert payload["pipeline_stages"]


def test_generate_variants_endpoint_returns_ab_variants(monkeypatch):
    client = _setup(monkeypatch, "gen_variants")
    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope("default"):
        narrative_id = create_narrative_record(label="Narrative", posts=["x"], risk_level="HIGH")

    monkeypatch.setattr(
        "app.response.content_generator.generate_ab_variants",
        lambda **kwargs: {
            "A": {"quality": 0.9, "char_count": 120, "id": 11},
            "B": {"quality": 0.8, "char_count": 118, "id": 12},
        },
    )

    resp = client.post(
        f"/api/v1/narratives/{narrative_id}/generate-variants?format_type=social_post",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["variants_generated"] == 2
    assert "A" in payload["variants"]
    assert "B" in payload["variants"]


def test_investigation_annotations_and_snapshots(monkeypatch):
    client = _setup(monkeypatch, "investigation_workspace")
    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope("default"):
        narrative_id = create_narrative_record(label='{"narrative_title":"Test"}', posts=["x"], risk_level="HIGH")

    ann_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/annotations",
        headers={"X-API-Key": "viewer-key"},
        json={"analyst_id": "case-analyst", "note": "Initial assessment recorded."},
    )
    assert ann_resp.status_code == 200
    assert ann_resp.json()["narrative_id"] == narrative_id

    list_resp = client.get(
        f"/api/v1/narratives/{narrative_id}/annotations",
        headers={"X-API-Key": "viewer-key"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["annotations"]

    snap_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/snapshots",
        headers={"X-API-Key": "viewer-key"},
        json={"analyst_id": "case-analyst", "title": "Initial case file snapshot"},
    )
    assert snap_resp.status_code == 200
    assert snap_resp.json()["narrative_id"] == narrative_id
    assert "summary" in snap_resp.json()

    pack_resp = client.get(
        f"/api/v1/narratives/{narrative_id}/evidence-pack",
        headers={"X-API-Key": "viewer-key"},
    )
    assert pack_resp.status_code == 200
    pack = pack_resp.json()
    assert "narrative" in pack
    assert "summary" in pack
    assert "provenance" in pack
    assert "lineage_report" in pack["provenance"]


def test_narrative_research_pack_returns_response_context(monkeypatch):
    client = _setup(monkeypatch, "research_pack")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.storage.database as database_module
    import app.response.content_generator as content_module

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps(
                {
                    "narrative_title": "Research Pack Narrative",
                    "narrative_description": "A structured narrative for research-pack testing.",
                    "recommended_action": "rebuttal",
                    "risk_factors": ["cross platform spread", "institution trust erosion"],
                }
            ),
            posts=["Claim one is spreading fast", "Claim two repeats across channels"],
            risk_level="HIGH",
        )
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        content_module._persist_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="social_post",
            content="A grounded corrective post",
            word_count=4,
            char_count=24,
            quality_score=0.85,
        )
        conn = database_module.get_connection()
        conn.execute(
            """
            INSERT INTO response_deployments
            (narrative_id, response_id, channel, deployment_status, reach_estimate, delivery_proof_json, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'), ?)
            """,
            (
                narrative_id,
                response_id,
                "webhook",
                "sent",
                800,
                json.dumps({"normalized_metrics": {"engagements": 41, "clicks": 6, "shares": 3}}),
                DEFAULT_TENANT_ID,
            ),
        )
        conn.commit()

    resp = client.get(
        f"/api/v1/narratives/{narrative_id}/research-pack",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["narrative_id"] == narrative_id
    assert "response_strategy" in payload
    assert "evidence" in payload
    assert "response_history" in payload
    assert payload["response_history"]["deployment_count"] >= 1
    assert payload["response_history"]["total_engagements"] == 41
    assert payload["response_strategy"]["strategy_id"] == "rebuttal"
    assert payload["operator_guidance"]


def test_response_run_endpoints_create_and_record_stage(monkeypatch):
    client = _setup(monkeypatch, "response_runs")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps(
                {
                    "narrative_title": "Run Narrative",
                    "narrative_description": "Narrative for orchestration state testing.",
                    "recommended_action": "reframing",
                    "risk_factors": ["framing contest"],
                }
            ),
            posts=["one", "two"],
            risk_level="HIGH",
        )

    create_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/response-runs",
        headers={"X-API-Key": "viewer-key"},
        json={
            "initiated_by": "dashboard",
            "strategy_id": "reframing",
            "mission_type": "narrative_response",
            "context": {"source": "test"},
        },
    )
    assert create_resp.status_code == 200
    run = create_resp.json()
    assert run["narrative_id"] == narrative_id
    assert run["strategy_id"] == "reframing"
    assert run["run_status"] == "IN_PROGRESS"
    assert run["stages"]
    assert run["stages"][0]["stage_name"] == "research_pack"

    run_id = run["id"]
    contract_resp = client.get(
        "/api/v1/response-runs/contracts",
        headers={"X-API-Key": "viewer-key"},
    )
    assert contract_resp.status_code == 200
    contracts = contract_resp.json()
    assert contracts["summary"]["stage_count"] >= 1
    assert any(item["stage_name"] == "strategy_selection" for item in contracts["stages"])

    stage_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "strategy_selection",
            "stage_status": "COMPLETED",
            "actor_id": "strategy_agent",
            "stage_order": 2,
            "output_payload": {"strategy_id": "reframing", "objective": "Shift the frame away from panic"},
            "evaluation": {"manager_verdict": "PASS", "gate": "ready_for_generation"},
        },
    )
    assert stage_resp.status_code == 200
    stage = stage_resp.json()
    assert stage["stage_name"] == "strategy_selection"
    assert stage["stage_status"] == "COMPLETED"
    assert stage["output_payload"]["strategy_id"] == "reframing"

    detail_resp = client.get(
        f"/api/v1/response-runs/{run_id}",
        headers={"X-API-Key": "viewer-key"},
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["current_stage"] == "strategy_selection"
    assert detail["summary"]["stage_count"] >= 2
    assert any(item["stage_name"] == "strategy_selection" for item in detail["stages"])

    list_resp = client.get(
        f"/api/v1/narratives/{narrative_id}/response-runs",
        headers={"X-API-Key": "viewer-key"},
    )
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert items
    assert items[0]["id"] == run_id


def test_response_run_stage_contracts_enforce_order_and_retry_limits(monkeypatch):
    client = _setup(monkeypatch, "response_run_policy")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps({"narrative_title": "Policy Narrative"}),
            posts=["one", "two"],
            risk_level="HIGH",
        )

    create_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/response-runs",
        headers={"X-API-Key": "viewer-key"},
        json={"initiated_by": "dashboard", "strategy_id": "rebuttal"},
    )
    assert create_resp.status_code == 200
    run_id = create_resp.json()["id"]

    skip_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "hook_generation",
            "stage_status": "COMPLETED",
            "actor_id": "hook_agent",
            "stage_order": 3,
            "output_payload": {"hooks": ["hook a"]},
        },
    )
    assert skip_resp.status_code == 400
    assert "requires prior completed stage" in skip_resp.json()["detail"]

    missing_output_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "strategy_selection",
            "stage_status": "COMPLETED",
            "actor_id": "strategy_agent",
            "stage_order": 2,
            "output_payload": {"strategy_id": "rebuttal"},
        },
    )
    assert missing_output_resp.status_code == 400
    assert "missing required output keys" in missing_output_resp.json()["detail"]

    first_attempt_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "strategy_selection",
            "stage_status": "FAILED",
            "actor_id": "strategy_agent",
            "stage_order": 2,
            "attempt_number": 1,
            "diagnosis": {"reason": "insufficient mission framing"},
        },
    )
    assert first_attempt_resp.status_code == 200

    second_attempt_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "strategy_selection",
            "stage_status": "COMPLETED",
            "actor_id": "strategy_agent",
            "stage_order": 2,
            "attempt_number": 2,
            "output_payload": {"strategy_id": "rebuttal", "objective": "Correct the false claim"},
        },
    )
    assert second_attempt_resp.status_code == 200

    third_attempt_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "strategy_selection",
            "stage_status": "FAILED",
            "actor_id": "strategy_agent",
            "stage_order": 2,
            "attempt_number": 3,
            "diagnosis": {"reason": "manual overrun"},
        },
    )
    assert third_attempt_resp.status_code == 400
    assert "exceeded retry budget" in third_attempt_resp.json()["detail"]


def test_response_run_manager_gate_requires_valid_verdict_and_can_open_rewrite(monkeypatch):
    client = _setup(monkeypatch, "response_run_manager_gate")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps({"narrative_title": "Manager Gate Narrative"}),
            posts=["one", "two"],
            risk_level="HIGH",
        )

    create_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/response-runs",
        headers={"X-API-Key": "viewer-key"},
        json={"initiated_by": "dashboard", "strategy_id": "rebuttal"},
    )
    assert create_resp.status_code == 200
    run_id = create_resp.json()["id"]

    for stage_name, stage_order, payload in [
        ("strategy_selection", 2, {"strategy_id": "rebuttal", "objective": "Correct the false claim"}),
        ("hook_generation", 3, {"hooks": ["hook a", "hook b"]}),
        ("body_generation", 4, {"body_blocks": ["body a"]}),
        ("cta_generation", 5, {"cta_options": ["cta a"]}),
        ("format_adaptation", 6, {"formats": ["statement"]}),
    ]:
        resp = client.post(
            f"/api/v1/response-runs/{run_id}/stages",
            headers={"X-API-Key": "viewer-key"},
            json={
                "stage_name": stage_name,
                "stage_status": "COMPLETED",
                "actor_id": f"{stage_name}_agent",
                "stage_order": stage_order,
                "output_payload": payload,
            },
        )
        assert resp.status_code == 200

    invalid_gate_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "evaluation_gate",
            "stage_status": "COMPLETED",
            "actor_id": "manager_agent",
            "stage_order": 7,
            "output_payload": {"manager_verdict": "REWRITE"},
            "evaluation": {"manager_verdict": "REWRITE"},
            "diagnosis": {"rewrite_target": "hook_generation"},
        },
    )
    assert invalid_gate_resp.status_code == 400
    assert "reason_codes" in invalid_gate_resp.json()["detail"]

    valid_gate_resp = client.post(
        f"/api/v1/response-runs/{run_id}/stages",
        headers={"X-API-Key": "viewer-key"},
        json={
            "stage_name": "evaluation_gate",
            "stage_status": "COMPLETED",
            "actor_id": "manager_agent",
            "stage_order": 7,
            "output_payload": {"manager_verdict": "REWRITE"},
            "evaluation": {"manager_verdict": "REWRITE"},
            "diagnosis": {
                "rewrite_target": "hook_generation",
                "reason_codes": ["LOW_GROUNDING", "WEAK_HOOK"],
                "instruction": "Make the opening sharper and evidence-led.",
            },
        },
    )
    assert valid_gate_resp.status_code == 200
    gate_stage = valid_gate_resp.json()
    assert gate_stage["evaluation"]["manager_verdict"] == "REWRITE"
    assert gate_stage["evaluation"]["next_action"] == "retry:hook_generation"
    assert gate_stage["diagnosis"]["rewrite_required"] is True

    rewrite_resp = client.post(
        f"/api/v1/response-runs/{run_id}/rewrite/hook_generation",
        headers={"X-API-Key": "viewer-key"},
        json={
            "requested_by": "dashboard",
            "reason_codes": ["LOW_GROUNDING", "WEAK_HOOK"],
            "instruction": "Retry with stronger grounding.",
        },
    )
    assert rewrite_resp.status_code == 200
    rewrite_stage = rewrite_resp.json()
    assert rewrite_stage["stage_name"] == "hook_generation"
    assert rewrite_stage["stage_status"] == "PENDING"
    assert rewrite_stage["attempt_number"] == 2
    assert rewrite_stage["diagnosis"]["rewrite_required"] is True


def test_response_run_components_can_be_synthesized_and_assembled(monkeypatch):
    client = _setup(monkeypatch, "response_run_components")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps({"narrative_title": "Component Narrative"}),
            posts=["one", "two"],
            risk_level="HIGH",
        )

    create_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/response-runs",
        headers={"X-API-Key": "viewer-key"},
        json={"initiated_by": "dashboard", "strategy_id": "rebuttal"},
    )
    assert create_resp.status_code == 200
    run_id = create_resp.json()["id"]

    for stage_name, stage_order, payload in [
        ("strategy_selection", 2, {"strategy_id": "rebuttal", "objective": "Correct the false claim"}),
        ("hook_generation", 3, {"hooks": ["Hook version one", "Hook version two"]}),
        ("body_generation", 4, {"body_blocks": ["Body block with evidence because it is documented."]}),
        ("cta_generation", 5, {"cta_options": ["Verify before you share."]}),
    ]:
        resp = client.post(
            f"/api/v1/response-runs/{run_id}/stages",
            headers={"X-API-Key": "viewer-key"},
            json={
                "stage_name": stage_name,
                "stage_status": "COMPLETED",
                "actor_id": f"{stage_name}_agent",
                "stage_order": stage_order,
                "output_payload": payload,
            },
        )
        assert resp.status_code == 200

    synth_resp = client.post(
        f"/api/v1/response-runs/{run_id}/components/synthesize",
        headers={"X-API-Key": "viewer-key"},
        json={"assembled_by": "dashboard"},
    )
    assert synth_resp.status_code == 200
    components = synth_resp.json()["components"]
    assert components
    assert any(item["component_type"] == "hook" for item in components)
    assert any(item["component_type"] == "body" for item in components)
    assert any(item["component_type"] == "cta" for item in components)

    list_resp = client.get(
        f"/api/v1/response-runs/{run_id}/components",
        headers={"X-API-Key": "viewer-key"},
    )
    assert list_resp.status_code == 200
    listed = list_resp.json()["components"]
    assert listed

    assemble_resp = client.post(
        f"/api/v1/response-runs/{run_id}/assemble",
        headers={"X-API-Key": "viewer-key"},
        json={"assembled_by": "dashboard", "format_type": "statement"},
    )
    assert assemble_resp.status_code == 200
    assembled = assemble_resp.json()
    assert assembled["run_id"] == run_id
    assert "Hook version one" in assembled["content"] or "Hook version two" in assembled["content"]
    assert assembled["components"]["body"]["overall_score"] is not None

    trace_resp = client.get(
        f"/api/v1/response-runs/{run_id}/build-trace",
        headers={"X-API-Key": "viewer-key"},
    )
    assert trace_resp.status_code == 200
    trace = trace_resp.json()
    assert trace["summary"]["component_count"] >= 3
    assert "hook" in trace["summary"]["component_types"]


def test_response_run_component_rewrite_and_materialize_final(monkeypatch):
    client = _setup(monkeypatch, "response_run_materialize")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps({"narrative_title": "Materialize Narrative"}),
            posts=["one", "two"],
            risk_level="HIGH",
        )

    create_resp = client.post(
        f"/api/v1/narratives/{narrative_id}/response-runs",
        headers={"X-API-Key": "viewer-key"},
        json={"initiated_by": "dashboard", "strategy_id": "rebuttal"},
    )
    assert create_resp.status_code == 200
    run_id = create_resp.json()["id"]

    for stage_name, stage_order, payload in [
        ("strategy_selection", 2, {"strategy_id": "rebuttal", "objective": "Correct the false claim"}),
        ("hook_generation", 3, {"hooks": ["Hook draft"]}),
        ("body_generation", 4, {"body_blocks": ["Body evidence because it is documented."]}),
        ("cta_generation", 5, {"cta_options": ["Verify before you share."]}),
    ]:
        resp = client.post(
            f"/api/v1/response-runs/{run_id}/stages",
            headers={"X-API-Key": "viewer-key"},
            json={
                "stage_name": stage_name,
                "stage_status": "COMPLETED",
                "actor_id": f"{stage_name}_agent",
                "stage_order": stage_order,
                "output_payload": payload,
            },
        )
        assert resp.status_code == 200

    synth_resp = client.post(
        f"/api/v1/response-runs/{run_id}/components/synthesize",
        headers={"X-API-Key": "viewer-key"},
        json={"assembled_by": "dashboard"},
    )
    assert synth_resp.status_code == 200
    hook_component = next(item for item in synth_resp.json()["components"] if item["component_type"] == "hook")

    rewrite_resp = client.post(
        f"/api/v1/response-runs/{run_id}/components/{hook_component['id']}/rewrite",
        headers={"X-API-Key": "viewer-key"},
        json={
            "rewritten_by": "dashboard",
            "updated_content": "Hook rewrite with stronger factual framing.",
            "reason_codes": ["WEAK_IMPACT"],
            "instruction": "Tighten the hook.",
        },
    )
    assert rewrite_resp.status_code == 200
    rewritten = rewrite_resp.json()
    assert rewritten["version"] == 2
    assert rewritten["rewrite_meta"]["rewritten_from_component_id"] == hook_component["id"]

    materialize_resp = client.post(
        f"/api/v1/response-runs/{run_id}/materialize-final",
        headers={"X-API-Key": "viewer-key"},
        json={"assembled_by": "dashboard", "format_type": "statement"},
    )
    assert materialize_resp.status_code == 200
    materialized = materialize_resp.json()
    assert materialized["response_id"] > 0
    assert materialized["format_id"] > 0

    trace_resp = client.get(
        f"/api/v1/response-runs/{run_id}/build-trace",
        headers={"X-API-Key": "viewer-key"},
    )
    assert trace_resp.status_code == 200
    trace = trace_resp.json()
    assert "deployment_history" in trace


def test_response_learning_endpoints_return_strategy_profiles(monkeypatch):
    client = _setup(monkeypatch, "response_learning")

    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.storage.database as database_module

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label=json.dumps({"narrative_title": "Learning Narrative"}),
            posts=["one", "two"],
            risk_level="HIGH",
        )
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp")
        conn = database_module.get_connection()
        conn.execute(
            """
            INSERT INTO response_deployments
            (narrative_id, response_id, channel, deployment_status, reach_estimate, delivery_proof_json, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'), ?)
            """,
            (
                narrative_id,
                response_id,
                "webhook",
                "evaluated:effective:pre=2.0000:post=0.9000:delta=-1.1000",
                900,
                json.dumps(
                    {
                        "strategy_id": "rebuttal",
                        "normalized_metrics": {"reach_estimate": 900, "engagements": 33},
                    }
                ),
                DEFAULT_TENANT_ID,
            ),
        )
        conn.commit()

    narrative_learning_resp = client.get(
        f"/api/v1/narratives/{narrative_id}/response-learnings",
        headers={"X-API-Key": "viewer-key"},
    )
    assert narrative_learning_resp.status_code == 200
    learning_payload = narrative_learning_resp.json()
    assert learning_payload["recommended_strategy"]["strategy_id"] == "rebuttal"
    assert learning_payload["strategy_profiles"]

    strategy_profile_resp = client.get(
        "/api/v1/strategies/rebuttal/effectiveness-profile",
        headers={"X-API-Key": "viewer-key"},
    )
    assert strategy_profile_resp.status_code == 200
    strategy_payload = strategy_profile_resp.json()
    assert strategy_payload["strategy_id"] == "rebuttal"
    assert strategy_payload["deployments"] >= 1


def test_narrative_brief_includes_provenance_context(monkeypatch):
    client = _setup(monkeypatch, "brief_provenance")
    from app.services.tenant_context import TenantScope, DEFAULT_TENANT_ID
    from app.storage.narrative_ops_repository import create_narrative_record

    with TenantScope(DEFAULT_TENANT_ID):
        narrative_id = create_narrative_record(
            label='{"narrative_title":"Brief Narrative"}',
            posts=["alpha", "beta"],
            risk_level="HIGH",
        )

    resp = client.get(
        f"/api/v1/narratives/{narrative_id}/brief",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert "provenance" in payload
    assert "evidence_pack_summary" in payload


def test_generate_brief_embeds_provenance_context(monkeypatch):
    from app.intelligence.analyst_brief import generate_brief

    monkeypatch.setattr(
        "app.intelligence.analyst_brief.get_generated_narrative",
        lambda narrative_id: {
            "id": narrative_id,
            "label": "{\"narrative_title\": \"Test Narrative\", \"summary\": \"Summary\"}",
            "risk_level": "HIGH",
            "posts_json": "[\"post one\", \"post two\"]",
            "actors_json": "[\"Actor A\"]",
            "velocity": 1.2,
            "lifecycle_state": "GROWING",
        },
    )
    monkeypatch.setattr("app.intelligence.analyst_brief.get_latest_nti_score", lambda narrative_id: None)
    monkeypatch.setattr("app.intelligence.analyst_brief.get_narrative_lifecycle_history", lambda narrative_id: [])
    monkeypatch.setattr("app.intelligence.analyst_brief.get_next_brief_version", lambda narrative_id: 1)
    monkeypatch.setattr("app.intelligence.analyst_brief.create_brief", lambda narrative_id, brief: None)

    class _Conn:
        def execute(self, *args, **kwargs):
            class _Rows:
                def fetchall(self):
                    return []
            return _Rows()

    monkeypatch.setattr("app.intelligence.analyst_brief.connect", lambda: _Conn())
    monkeypatch.setattr("app.intelligence.analyst_brief.return_connection", lambda conn: None)
    monkeypatch.setattr(
        "app.services.investigation_workspace.build_evidence_pack",
        lambda narrative_id: {
            "summary": {"post_count": 2, "trajectory_points": 3},
            "provenance": {"summary": {"edge_count": 4, "source_types": ["raw_event", "collector_run"]}},
        },
    )

    brief = generate_brief(55)

    assert brief is not None
    assert brief["provenance"]["summary"]["edge_count"] == 4
    assert brief["evidence_pack_summary"]["trajectory_points"] == 3


def test_sources_reliability_returns_200(monkeypatch):
    client = _setup(monkeypatch, "src_rel")
    resp = client.get("/api/v1/sources/reliability", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200


def test_cib_flagged_returns_200(monkeypatch):
    client = _setup(monkeypatch, "cib_flagged")
    resp = client.get("/api/v1/cib/flagged", headers={"X-API-Key": "viewer-key"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "items" in payload or isinstance(payload, dict)


def test_cib_flagged_requires_auth(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    client = _setup(monkeypatch, "cib_auth")
    resp = client.get("/api/v1/cib/flagged")
    assert resp.status_code == 401


def test_cib_scan_requires_admin(monkeypatch):
    client = _setup(monkeypatch, "cib_scan_auth")
    resp = client.post(
        "/api/v1/admin/cib/scan",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 403


def test_cib_scan_admin_succeeds(monkeypatch):
    client = _setup(monkeypatch, "cib_scan")
    resp = client.post(
        "/api/v1/admin/cib/scan?hours_back=1",
        headers={"X-API-Key": "admin-key"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["action"] == "cib_scan"
    assert "scanned" in data["metadata"]


def test_webhook_ingest_requires_admin(monkeypatch):
    client = _setup(monkeypatch, "webhook_auth")
    resp = client.post(
        "/api/v1/ingest/webhook/test_source",
        headers={"X-API-Key": "viewer-key"},
        json={"title": "Test", "content": "Content", "url": "http://example.com"},
    )
    assert resp.status_code == 403


def test_webhook_ingest_enqueues_event(monkeypatch):
    client = _setup(monkeypatch, "webhook_enqueue")
    resp = client.post(
        "/api/v1/ingest/webhook/test_source",
        headers={"X-API-Key": "admin-key"},
        json={
            "title": "Test narrative event",
            "content": "India policy discussion",
            "url": "http://example.com/1",
            "author": "test_author",
            "platform": "webhook",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["action"] == "webhook_ingest"
    assert data["metadata"]["source"] == "test_source"


def test_webhook_ingest_bad_payload_returns_500(monkeypatch):
    """Empty body should fail gracefully."""
    client = _setup(monkeypatch, "webhook_bad")
    resp = client.post(
        "/api/v1/ingest/webhook/bad_source",
        headers={"X-API-Key": "admin-key"},
        # no json body
    )
    assert resp.status_code in (422, 500)


def test_sources_reliability_limit_param(monkeypatch):
    client = _setup(monkeypatch, "src_rel_limit")
    resp = client.get(
        "/api/v1/sources/reliability?limit=5",
        headers={"X-API-Key": "viewer-key"},
    )
    assert resp.status_code == 200
