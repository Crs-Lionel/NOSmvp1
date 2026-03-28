"""Tests for retention_repository — purge functions on SQLite."""
from pathlib import Path
from uuid import uuid4


def _setup(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATA_RETENTION_DAYS", "1")


def test_purge_expired_events_removes_expired_rows(monkeypatch):
    _setup(monkeypatch, "retention_events")

    from app.config import settings as settings_module
    from app.storage import database as db_module

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    # Insert one row with an already-expired timestamp
    db_module.insert_event(
        {
            "event_id": "old-event",
            "fingerprint": "fp-old",
            "platform": "test",
            "source": "test",
            "community": "",
            "author": "tester",
            "title": "old",
            "content": "content",
            "url": "https://example.com",
            "created_at": "2000-01-01T00:00:00+00:00",
            "language": "en",
            "metadata": {},
        }
    )

    from app.storage.retention_repository import purge_expired_events

    deleted = purge_expired_events()
    assert deleted >= 1


def test_purge_expired_events_keeps_fresh_rows(monkeypatch):
    _setup(monkeypatch, "retention_keep")

    from app.config import settings as settings_module
    from app.storage import database as db_module

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    from datetime import datetime, timezone

    db_module.insert_event(
        {
            "event_id": "fresh-event",
            "fingerprint": "fp-fresh",
            "platform": "test",
            "source": "test",
            "community": "",
            "author": "tester",
            "title": "fresh",
            "content": "content",
            "url": "https://example.com",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "language": "en",
            "metadata": {},
        }
    )

    from app.storage.retention_repository import purge_expired_events

    deleted = purge_expired_events()
    assert deleted == 0


def test_run_all_purges_returns_summary(monkeypatch):
    _setup(monkeypatch, "retention_all")

    from app.config import settings as settings_module
    from app.storage import database as db_module

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    from app.storage.retention_repository import run_all_purges

    summary = run_all_purges()
    assert isinstance(summary, dict)
    assert "narrative_events" in summary or "events" in summary
    assert "dead_letter_queue" in summary or "dead_letters" in summary or "audit_log" in summary
