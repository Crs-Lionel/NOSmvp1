import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_unified_activity_frame_includes_legacy_and_event_rows(monkeypatch):
    base_dir = Path("tests_artifacts") / f"repository_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()

    database_module.insert_legacy_narrative(
        source="reddit:test",
        content="Legacy narrative row",
        author="legacy-user",
        url="https://example.com/legacy",
    )
    database_module.insert_event(
        {
            "event_id": "evt-2",
            "fingerprint": "fp-2",
            "platform": "rss",
            "source": "Test Feed",
            "community": "news",
            "author": "event-user",
            "title": "Event title",
            "content": "Event content",
            "url": "https://example.com/event",
            "created_at": datetime.now(timezone.utc),
            "language": "en",
            "metadata": {},
        }
    )

    import app.storage.narrative_repository as repository_module
    repository_module = importlib.reload(repository_module)

    df, total = repository_module.get_activity_frame()
    texts = repository_module.get_activity_texts()

    assert total == 2
    assert set(df["storage_table"]) == {"narrative_events"}
    assert "Legacy narrative row" in texts
    assert "Event title Event content" in texts
