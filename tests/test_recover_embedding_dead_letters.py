from __future__ import annotations

import importlib
from pathlib import Path
from uuid import uuid4


def _setup_db(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module
    import app.storage.database as database_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)
    database_module = importlib.reload(database_module)
    database_module.init_db()
    return database_module


def test_recover_embedding_dead_letters_recovers_and_deletes(monkeypatch):
    database_module = _setup_db(monkeypatch, "recover_dead_letters")

    from app.storage.dead_letter_repository import record_dead_letter
    from scripts import recover_embedding_dead_letters as script

    record_dead_letter("filter", {"event_id": "evt-1", "content": "hello world", "metadata": {}}, "boom", "embedding_worker")
    result = script.recover(limit=10, delete_recovered=True)

    conn = database_module.get_connection()
    event_count = conn.execute("SELECT COUNT(*) FROM narrative_events WHERE event_id = ?", ("evt-1",)).fetchone()[0]
    dead_letter_count = conn.execute("SELECT COUNT(*) FROM dead_letter_events").fetchone()[0]

    assert result["recovered"] == 1
    assert event_count == 1
    assert dead_letter_count == 0
