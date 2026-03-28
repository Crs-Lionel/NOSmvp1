import importlib
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from starlette.requests import Request


def _configure_sqlite_file(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))


def test_rate_limit_key_is_tenant_scoped_when_multi_tenant_enabled(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("MULTI_TENANT", "true")
    _configure_sqlite_file(monkeypatch, "api_rate_limit")

    from app.config import settings as settings_module
    import app.api.main as api_main

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/health",
        "headers": [],
        "client": ("203.0.113.5", 12345),
        "scheme": "http",
        "server": ("testserver", 80),
        "query_string": b"",
    }
    request = Request(scope)

    monkeypatch.setattr(api_main, "is_multi_tenant_enabled", lambda: True)
    monkeypatch.setattr(api_main, "get_tenant_id", lambda: "tenant-a")
    key_a = api_main._rate_limit_key(request)

    monkeypatch.setattr(api_main, "get_tenant_id", lambda: "tenant-b")
    key_b = api_main._rate_limit_key(request)

    assert key_a == "tenant:tenant-a"
    assert key_b == "tenant:tenant-b"
    assert key_a != key_b


def test_health_endpoint_allows_local_mode(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_health")

    from app.config import settings as settings_module
    import app.api.main as api_main
    import app.services.auth as auth_module
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    auth_module = importlib.reload(auth_module)
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    client = TestClient(api_main.app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert "metrics" in payload


def test_runs_endpoint_requires_auth_in_dev(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_runs")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")

    from app.config import settings as settings_module
    import app.api.main as api_main
    import app.services.auth as auth_module
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    auth_module = importlib.reload(auth_module)
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    client = TestClient(api_main.app)
    response = client.get("/api/v1/runs")
    assert response.status_code == 401

    response = client.get("/api/v1/runs", auth=("admin", "secret"))
    assert response.status_code == 200


def test_auth_rate_limit_returns_429_after_repeated_failures(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("AUTH_RATE_LIMIT_FAILURES", "2")
    _configure_sqlite_file(monkeypatch, "api_auth_rate_limit")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.reset_connection()
    database_module.init_db()

    client = TestClient(api_main.app)
    assert client.get("/api/v1/runs", auth=("admin", "wrong")).status_code == 401
    assert client.get("/api/v1/runs", auth=("admin", "wrong")).status_code == 401
    blocked = client.get("/api/v1/runs", auth=("admin", "wrong"))
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"]


def test_events_endpoint_supports_api_key_and_pagination(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_events")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_VIEWER_KEY", "viewer-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()
    database_module.insert_event(
        {
            "event_id": "evt-1",
            "fingerprint": "fp-1",
            "platform": "reddit",
            "source": "reddit",
            "community": "worldnews",
            "author": "user1",
            "title": "hello",
            "content": "content 1",
            "url": "https://example.com/1",
            "created_at": "2026-03-16T00:00:00+00:00",
            "language": "en",
            "metadata": {},
        }
    )

    client = TestClient(api_main.app)
    response = client.get(
        "/api/v1/events?limit=1&offset=0&source=reddit",
        headers={"X-API-Key": "viewer-key"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["pagination"]["count"] == 1
    assert payload["filters"]["source"] == "reddit"


def test_dead_letters_endpoint_requires_admin_role(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_dead_letters")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_VIEWER_KEY", "viewer-key")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    import app.services.auth as auth_module
    from app.storage import database as database_module
    from app.storage.dead_letter_repository import record_dead_letter

    settings_module.get_settings.cache_clear()
    auth_module = importlib.reload(auth_module)
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()
    record_dead_letter("raw", {"content": "x"}, "boom", "clean_worker")

    client = TestClient(api_main.app)
    response = client.get("/api/v1/dead-letters", headers={"X-API-Key": "viewer-key"})
    assert response.status_code == 403

    response = client.get("/api/v1/dead-letters", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200


def test_audit_endpoint_returns_audit_events(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_audit")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    import app.services.auth as auth_module
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    auth_module = importlib.reload(auth_module)
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    client = TestClient(api_main.app)
    response = client.get("/api/v1/health", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200

    response = client.get("/api/v1/audit", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["pagination"]["count"] >= 1


def test_workers_endpoint_returns_worker_state(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_workers")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module
    from app.workers.run_workers import start_workers

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()
    start_workers()

    client = TestClient(api_main.app)
    response = client.get("/api/v1/workers", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] >= 1


def test_admin_endpoints_write_audit_records(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_admin_audit")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    client = TestClient(api_main.app)
    client.get("/api/v1/audit", headers={"X-API-Key": "admin-key"})
    response = client.get("/api/v1/audit", headers={"X-API-Key": "admin-key"})
    payload = response.json()
    assert any(item["resource"] == "audit_log" for item in payload["items"])


def test_admin_write_endpoints_are_audited(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    _configure_sqlite_file(monkeypatch, "api_admin_write")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.reset_connection()
    database_module.init_db()

    client = TestClient(api_main.app)
    response = client.post("/api/v1/admin/queues/clear", headers={"X-API-Key": "admin-key"}, json={})
    assert response.status_code == 200
    assert response.json()["action"] == "clear_queues"

    response = client.post("/api/v1/admin/workers/clean_worker/release", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200

    audit_response = client.get("/api/v1/audit", headers={"X-API-Key": "admin-key"})
    resources = {item["resource"] for item in audit_response.json()["items"]}
    assert "queue_clear" in resources
    assert "worker_release" in resources


def test_admin_alert_and_metric_operations_are_audited(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")
    _configure_sqlite_file(monkeypatch, "api_admin_ops")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.reset_connection()
    database_module.init_db()

    client = TestClient(api_main.app)
    response = client.post("/api/v1/admin/alerts/publish", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200
    assert response.json()["action"] == "publish_alerts"

    response = client.post("/api/v1/admin/metrics/export", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200
    assert response.json()["action"] == "export_metrics"

    audit_response = client.get("/api/v1/audit", headers={"X-API-Key": "admin-key"})
    resources = {item["resource"] for item in audit_response.json()["items"]}
    assert "alerts_publish" in resources
    assert "metrics_export" in resources


def test_narratives_responses_and_deployments_api(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")
    _configure_sqlite_file(monkeypatch, "api_narrative_ops")

    from app.config import settings as settings_module
    import app.api.main as api_main
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    api_main = importlib.reload(api_main)
    database_module.reset_connection()
    database_module.init_db()

    client = TestClient(api_main.app)
    generate_response_result = client.post(
        "/api/v1/admin/responses/generate",
        headers={"X-API-Key": "admin-key"},
        json={
            "label": "Narrative Y",
            "posts": ["post one", "post two"],
            "actors": ["actor1"],
            "risk_level": "LOW",
        },
    )
    assert generate_response_result.status_code == 200
    narrative_id = generate_response_result.json()["metadata"]["narrative_id"]
    response_id = generate_response_result.json()["metadata"]["response_id"]

    narratives = client.get("/api/v1/narratives", headers={"X-API-Key": "admin-key"})
    responses = client.get("/api/v1/responses", headers={"X-API-Key": "admin-key"})
    assert narratives.status_code == 200
    assert responses.status_code == 200
    assert narratives.json()["pagination"]["total"] >= 1
    assert responses.json()["pagination"]["total"] >= 1

    deployment = client.post(
        "/api/v1/admin/deployments/create",
        headers={"X-API-Key": "admin-key"},
        json={
            "narrative_id": narrative_id,
            "response_id": response_id,
            "channel": "api",
        },
    )
    assert deployment.status_code == 200

    deployments = client.get("/api/v1/deployments", headers={"X-API-Key": "admin-key"})
    assert deployments.status_code == 200
    assert deployments.json()["pagination"]["total"] >= 1
