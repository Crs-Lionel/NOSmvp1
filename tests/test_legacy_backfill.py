import importlib
from pathlib import Path
from uuid import uuid4


def test_legacy_narratives_are_backfilled_into_events(monkeypatch):
    base_dir = Path("tests_artifacts") / f"legacy_backfill_{uuid4().hex}"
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
        source="legacy-source",
        content="Legacy content",
        author="legacy-author",
        url="https://example.com/legacy",
    )

    database_module.init_db()

    event_row = database_module.cursor.execute(
        """
        SELECT COUNT(*)
        FROM narrative_events
        WHERE legacy_narrative_id IS NOT NULL
        """
    ).fetchone()

    assert event_row[0] == 1

    import app.storage.narrative_repository as repository_module
    repository_module = importlib.reload(repository_module)
    df, total = repository_module.get_activity_frame()

    # The unified activity stream should expose the canonical event row,
    # not duplicate the backfilled legacy row.
    assert total == 1
    assert len(df[df["storage_table"] == "narrative_events"]) == 1
