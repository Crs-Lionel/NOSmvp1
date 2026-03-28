from pathlib import Path
from uuid import uuid4

from app.storage import database as database_module
from app.storage.worker_state_repository import get_worker_state_summary, record_worker_heartbeat


def test_worker_state_repository_tracks_workers(monkeypatch):
    tmp_path = Path("tests_artifacts") / f"workers_{uuid4().hex}"
    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "workers.db"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    record_worker_heartbeat("clean_worker", "thread", "memory", "healthy", {"thread_name": "clean_worker"})
    summary = get_worker_state_summary()
    assert summary["workers"] == 1
    assert summary["healthy_workers"] == 1


def test_worker_state_repository_tolerates_missing_table(monkeypatch):
    tmp_path = Path("tests_artifacts") / f"workers_missing_{uuid4().hex}"
    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "workers.db"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module
    import sqlite3

    settings_module.get_settings.cache_clear()
    database_module.reset_connection()

    conn = sqlite3.connect(str(tmp_path / "workers.db"))
    conn.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.commit()
    conn.close()

    record_worker_heartbeat("clean_worker", "thread", "memory", "healthy", {"thread_name": "clean_worker"})
    summary = get_worker_state_summary()
    assert summary["workers"] == 0
