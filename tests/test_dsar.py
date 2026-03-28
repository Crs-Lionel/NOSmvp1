"""Tests for DSAR delete_subject cascade."""
import importlib
import pytest
from pathlib import Path
from uuid import uuid4


@pytest.fixture()
def isolated_db(monkeypatch, tmp_path):
    """Give each test its own SQLite database."""
    db_path = tmp_path / "test_dsar.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("MULTI_TENANT", "false")

    from app.config import settings as settings_module
    settings_module.get_settings.cache_clear()

    import app.storage.database as db_module
    db_module = importlib.reload(db_module)
    db_module.init_db()
    return db_module


def test_delete_subject_dry_run_does_not_delete(isolated_db, monkeypatch):
    from datetime import datetime, timezone
    isolated_db.insert_event({
        "event_id": "evt-dsar-1",
        "fingerprint": "fp-dsar-1",
        "platform": "rss",
        "source": "Feed",
        "community": "news",
        "author": "suspect_author",
        "title": "Title",
        "content": "test content",
        "url": "https://example.com/1",
        "created_at": datetime.now(timezone.utc),
        "language": "en",
        "metadata": {},
    })

    import app.services.dsar as dsar_module
    dsar_module = importlib.reload(dsar_module)

    report = dsar_module.delete_subject("suspect_author", dry_run=True, analyst_id="admin")

    assert report.dry_run is True
    assert report.success is True
    assert report.rows_deleted.get("narrative_events", 0) == 1

    # Dry run: row must still exist
    row = isolated_db.cursor.execute(
        "SELECT author FROM narrative_events WHERE event_id = ?", ("evt-dsar-1",)
    ).fetchone()
    assert row is not None
    assert row[0] == "suspect_author"


def test_delete_subject_executes_cascade(isolated_db, monkeypatch):
    from datetime import datetime, timezone
    isolated_db.insert_event({
        "event_id": "evt-dsar-2",
        "fingerprint": "fp-dsar-2",
        "platform": "twitter",
        "source": "Feed",
        "community": "social",
        "author": "delete_me",
        "title": "Title 2",
        "content": "another content",
        "url": "https://example.com/2",
        "created_at": datetime.now(timezone.utc),
        "language": "en",
        "metadata": {},
    })

    import app.services.dsar as dsar_module
    dsar_module = importlib.reload(dsar_module)

    report = dsar_module.delete_subject("delete_me", dry_run=False, analyst_id="admin_user")

    assert report.success is True
    assert not report.dry_run
    assert report.rows_deleted.get("narrative_events", 0) == 1

    row = isolated_db.cursor.execute(
        "SELECT author FROM narrative_events WHERE author = ?", ("delete_me",)
    ).fetchone()
    assert row is None


def test_delete_subject_requires_analyst_id():
    import app.services.dsar as dsar_module
    with pytest.raises(ValueError, match="analyst_id"):
        dsar_module.delete_subject("@user", dry_run=True, analyst_id="")


def test_delete_subject_requires_entity_ref():
    import app.services.dsar as dsar_module
    with pytest.raises(ValueError, match="entity_ref"):
        dsar_module.delete_subject("", dry_run=True, analyst_id="admin")


def test_delete_subject_zero_rows_still_succeeds(isolated_db):
    import app.services.dsar as dsar_module
    dsar_module = importlib.reload(dsar_module)

    report = dsar_module.delete_subject("nonexistent_entity", dry_run=False, analyst_id="admin")
    assert report.success is True
    assert report.total_rows() == 0
