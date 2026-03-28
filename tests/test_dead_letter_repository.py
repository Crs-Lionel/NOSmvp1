from pathlib import Path
from uuid import uuid4

from app.storage import database as database_module
from app.storage.dead_letter_repository import get_dead_letter_count, record_dead_letter


def test_dead_letter_repository_records_events(monkeypatch):
    tmp_path = Path("tests_artifacts") / f"dead_letters_{uuid4().hex}"
    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "dead-letters.db"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    record_dead_letter("raw", {"content": "hello"}, "boom", "clean_worker")
    assert get_dead_letter_count() == 1
