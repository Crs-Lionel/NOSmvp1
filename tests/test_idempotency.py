import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_normalized_events_are_idempotent(monkeypatch):
    base_dir = Path("tests_artifacts") / f"idempotency_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()

    from app.services.normalizer import normalize_event

    event = normalize_event(
        platform="rss",
        source="Test Feed",
        community="news",
        author="author",
        title="Repeatable title",
        content="Repeatable content",
        url="https://example.com/item",
        created_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        metadata={"feed": "test"},
    )

    database_module.insert_event(event)
    database_module.insert_event(event)

    row = database_module.cursor.execute(
        "SELECT COUNT(*) FROM narrative_events WHERE fingerprint = ?",
        (event["fingerprint"],)
    ).fetchone()

    assert row[0] == 1
