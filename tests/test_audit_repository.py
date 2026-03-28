from pathlib import Path
from uuid import uuid4

from app.storage import database as database_module
from app.storage.audit_repository import get_audit_summary, record_audit_event


def test_audit_repository_records_events(monkeypatch):
    tmp_path = Path("tests_artifacts") / f"audit_{uuid4().hex}"
    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "audit.db"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    record_audit_event(
        actor_type="api_key",
        actor_id="viewer",
        role="viewer",
        action="authenticate",
        status="success",
        resource="api",
        detail="ok",
    )
    summary = get_audit_summary(hours=24)
    assert summary["total_events"] == 1
