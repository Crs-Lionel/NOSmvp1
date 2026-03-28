import importlib
import json
import threading
import http.server
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


class _CaptureHandler(http.server.BaseHTTPRequestHandler):
    received: list = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        _CaptureHandler.received.append(
            {
                "body": json.loads(body.decode("utf-8")),
                "headers": dict(self.headers),
            }
        )
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        return None


@pytest.fixture()
def webhook_server():
    _CaptureHandler.received.clear()
    server = http.server.HTTPServer(("127.0.0.1", 0), _CaptureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", _CaptureHandler.received
    finally:
        server.shutdown()
        thread.join(timeout=2)


def _configure_sqlite_file(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))


def _setup_client(monkeypatch, name: str, webhook_url: str) -> TestClient:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "test-admin-key")
    monkeypatch.setenv("DEPLOY_WEBHOOK_URL", webhook_url)
    monkeypatch.delenv("DEPLOY_WEBHOOK_TOKEN", raising=False)
    monkeypatch.delenv("DEPLOY_WEBHOOK_SECRET", raising=False)
    _configure_sqlite_file(monkeypatch, name)

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.reset_connection()
    database_module.init_db()
    return TestClient(api_main.app)


def _seed_narrative_and_format(monkeypatch, content: str = "Test counter-narrative content") -> tuple[TestClient, int, int]:
    client = _setup_client(monkeypatch, "api_deploy_loop", "http://127.0.0.1:1/unused")
    return client, 0, 0


def _seed_records(content: str):
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    from app.storage.content_repository import create_content_format

    narrative_id = create_narrative_record(
        label="test-api-proof",
        posts=["seed post"],
        risk_level="HIGH",
    )
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text="seeded response",
    )
    format_id = create_content_format(
        narrative_id=narrative_id,
        response_id=response_id,
        format_type="social_post",
        content=content,
        word_count=len(content.split()),
        char_count=len(content),
        quality_score=0.95,
    )
    assert format_id is not None
    return narrative_id, format_id


def _auth_headers():
    return {"X-API-Key": "test-admin-key"}


def test_approval_queue_shows_pending_format(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_approval_queue", webhook_url)
    narrative_id, format_id = _seed_records("Pending approval content")

    response = client.get("/api/v1/responses/approval-queue", headers=_auth_headers())

    assert response.status_code == 200
    payload = response.json()
    item = next(item for item in payload["queue"] if item["format_id"] == format_id)
    assert item["narrative_id"] == narrative_id
    assert item["approval_status"] == "PENDING"
    assert "policy_preview" in item
    assert "approval_blocked" in item


def test_approve_format_transitions_status(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_approve_format", webhook_url)
    _, format_id = _seed_records("Approve me")

    response = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "api-proof", "note": "approved"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "APPROVED"


def test_approval_check_endpoint_reports_failed_rules(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_approval_check", webhook_url)
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    from app.storage.content_repository import create_content_format

    narrative_id = create_narrative_record(
        label="critical-narrative",
        posts=["seed post"],
        risk_level="CRITICAL",
    )
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text="seeded response",
    )
    format_id = create_content_format(
        narrative_id=narrative_id,
        response_id=response_id,
        format_type="social_post",
        content="Needs stricter review",
        word_count=3,
        char_count=19,
        quality_score=0.42,
        factual_review_status="BLOCK_REVIEW",
        strategy_id="rebuttal",
    )

    response = client.post(
        f"/api/v1/responses/{format_id}/approval-check",
        headers=_auth_headers(),
        json={"action": "approve", "analyst_id": "api-proof", "note": ""},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["allow"] is False
    failed_rule_ids = {rule["id"] for rule in payload["failed_rules"]}
    assert "minimum_quality_score" in failed_rule_ids
    assert "factual_review_not_blocked" in failed_rule_ids
    assert "critical_requires_note" in failed_rule_ids


def test_approve_format_returns_422_when_policy_blocks(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_approve_policy_block", webhook_url)
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    from app.storage.content_repository import create_content_format

    narrative_id = create_narrative_record(
        label="critical-narrative",
        posts=["seed post"],
        risk_level="CRITICAL",
    )
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text="seeded response",
    )
    format_id = create_content_format(
        narrative_id=narrative_id,
        response_id=response_id,
        format_type="social_post",
        content="Needs stricter review",
        word_count=3,
        char_count=19,
        quality_score=0.42,
        factual_review_status="BLOCK_REVIEW",
        strategy_id="rebuttal",
    )

    response = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "api-proof", "note": ""},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["allow"] is False


def test_response_approval_policy_bundle_changes_runtime_behavior(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_response_approval_policy_bundle", webhook_url)
    narrative_id, format_id = _seed_records("Bundle-governed asset")

    push = client.post(
        "/api/v1/admin/policy/push",
        headers=_auth_headers(),
        json={
            "policy_type": "response_approval",
            "semver": "v1.0.0",
            "description": "Tighten approval quality threshold for governed assets",
            "content": {
                "rules": [
                    {
                        "id": "analyst_required",
                        "actions": ["approve"],
                        "predicate": "analyst_present",
                        "enforcement": "require",
                    },
                    {
                        "id": "minimum_quality_score",
                        "actions": ["approve"],
                        "predicate": "min_quality",
                        "params": {"min": 0.97},
                        "enforcement": "require",
                    },
                ]
            },
        },
    )
    assert push.status_code == 201
    assert push.json()["activated"] is True

    check = client.post(
        f"/api/v1/responses/{format_id}/approval-check",
        headers=_auth_headers(),
        json={"action": "approve", "analyst_id": "api-proof", "note": "ready"},
    )
    assert check.status_code == 200
    payload = check.json()
    assert payload["allow"] is False
    assert any(rule["id"] == "minimum_quality_score" for rule in payload["failed_rules"])

    queue = client.get("/api/v1/responses/approval-queue", headers=_auth_headers())
    assert queue.status_code == 200
    item = next(item for item in queue.json()["queue"] if item["format_id"] == format_id)
    assert item["approval_blocked"] is True
    assert "minimum_quality_score" in item["blocking_rule_ids"]

    approve = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "api-proof", "note": "ready"},
    )
    assert approve.status_code == 422


def test_deploy_posts_to_webhook(monkeypatch, webhook_server):
    webhook_url, received = webhook_server
    client = _setup_client(monkeypatch, "api_deploy_webhook", webhook_url)
    narrative_id, format_id = _seed_records("Webhook API deploy content")

    approve_response = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "api-proof", "note": "approved"},
    )
    assert approve_response.status_code == 200

    deploy_response = client.post(
        f"/api/v1/narratives/{narrative_id}/deploy",
        headers=_auth_headers(),
        json={"channel_filter": ["webhook"]},
    )

    assert deploy_response.status_code == 200
    assert "webhook" in deploy_response.json()["successful_channels"]
    assert len(received) == 1
    assert received[0]["body"]["narrative_id"] == narrative_id
    assert received[0]["body"]["content"] == "Webhook API deploy content"


def test_deploy_respects_approval_gate(monkeypatch, webhook_server):
    webhook_url, received = webhook_server
    client = _setup_client(monkeypatch, "api_deploy_gate", webhook_url)
    narrative_id, _ = _seed_records("Should remain pending")

    deploy_response = client.post(
        f"/api/v1/narratives/{narrative_id}/deploy",
        headers=_auth_headers(),
        json={"channel_filter": ["webhook"]},
    )

    assert deploy_response.status_code == 200
    assert deploy_response.json()["successful_channels"] == []
    assert received == []


def test_deployments_list_shows_sent_record(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_deployments_list", webhook_url)
    narrative_id, format_id = _seed_records("Deployment list content")

    approve_response = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "api-proof", "note": "approved"},
    )
    assert approve_response.status_code == 200

    deploy_response = client.post(
        f"/api/v1/narratives/{narrative_id}/deploy",
        headers=_auth_headers(),
        json={"channel_filter": ["webhook"]},
    )
    assert deploy_response.status_code == 200

    deployments = client.get("/api/v1/deployments", headers=_auth_headers())
    assert deployments.status_code == 200
    item = next(item for item in deployments.json()["items"] if item["narrative_id"] == narrative_id)
    assert item["deployment_status"] == "sent"
    assert item["channel"] == "webhook"


def test_approve_format_conflict_returns_409(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    client = _setup_client(monkeypatch, "api_approve_conflict", webhook_url)
    _, format_id = _seed_records("Conflict me")

    first = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "a1", "expected_version": 0},
    )
    second = client.post(
        f"/api/v1/responses/{format_id}/approve",
        headers=_auth_headers(),
        json={"analyst_id": "a2", "expected_version": 0},
    )

    assert first.status_code == 200
    assert second.status_code == 409


def test_request_edit_enforces_cycle_cap(monkeypatch, webhook_server):
    webhook_url, _ = webhook_server
    monkeypatch.setenv("APPROVAL_MAX_EDIT_CYCLES", "1")
    client = _setup_client(monkeypatch, "api_edit_cycle_cap", webhook_url)
    _, format_id = _seed_records("Edit cap")

    first = client.post(
        f"/api/v1/responses/{format_id}/request-edit",
        headers=_auth_headers(),
        json={"analyst_id": "a1", "edit_note": "needs work", "expected_version": 0},
    )
    resubmit = client.post(
        f"/api/v1/responses/{format_id}/submit-edit",
        headers=_auth_headers(),
        json={"analyst_id": "a1", "edited_text": "fixed", "expected_version": 1},
    )
    second = client.post(
        f"/api/v1/responses/{format_id}/request-edit",
        headers=_auth_headers(),
        json={"analyst_id": "a1", "edit_note": "again", "expected_version": 2},
    )

    assert first.status_code == 200
    assert resubmit.status_code == 200
    assert second.status_code == 422
