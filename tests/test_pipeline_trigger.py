"""Tests for async pipeline trigger endpoint and run_ingestion_async."""
import importlib
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4


def _setup(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")


def test_pipeline_trigger_endpoint_requires_admin(monkeypatch):
    _setup(monkeypatch, "pipeline_trigger_auth")
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("API_VIEWER_KEY", "viewer-key")
    monkeypatch.setenv("API_ADMIN_KEY", "admin-key")

    from app.config import settings as settings_module
    import app.api.main as api_main
    import app.services.auth as auth_module
    from app.storage import database as database_module
    from fastapi.testclient import TestClient

    settings_module.get_settings.cache_clear()
    importlib.reload(auth_module)
    api_main = importlib.reload(api_main)
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    client = TestClient(api_main.app)

    _mock_result = {
        "total_sources": 0, "scheduled_sources": 0,
        "successful_sources": 0, "failed_sources": 0,
        "velocity": 1.0, "adaptive_workers": 1, "results": [],
    }

    # Viewer key should be rejected
    response = client.post("/api/v1/admin/pipeline/trigger", headers={"X-API-Key": "viewer-key"})
    assert response.status_code == 403

    # Admin key should be allowed; mock the pipeline to avoid network calls
    async def _fake_ingestion():
        return _mock_result

    with patch("app.pipeline.ingestion_pipeline.run_ingestion_async", side_effect=_fake_ingestion):
        response = client.post("/api/v1/admin/pipeline/trigger", headers={"X-API-Key": "admin-key"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["action"] == "trigger_pipeline"
    assert payload["status"] == "success"


def test_run_ingestion_async_returns_dict(monkeypatch):
    """run_ingestion_async should return the same shape as run_ingestion."""
    import asyncio
    _setup(monkeypatch, "pipeline_async")

    from app.config import settings as settings_module
    from app.storage import database as database_module

    settings_module.get_settings.cache_clear()
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    from app.pipeline.ingestion_pipeline import run_ingestion_async

    result = asyncio.run(run_ingestion_async())
    assert isinstance(result, dict)
    assert "total_sources" in result
    assert "successful_sources" in result
    assert "failed_sources" in result
