import importlib
import sqlite3
import warnings
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_init_db_and_insert_event(monkeypatch):
    base_dir = Path("tests_artifacts") / f"database_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module

    database_module = importlib.reload(database_module)
    database_module.init_db()

    database_module.insert_event(
        {
            "event_id": "evt-1",
            "fingerprint": "fp-1",
            "platform": "rss",
            "source": "Test Source",
            "community": "news",
            "author": None,
            "title": "Test Event",
            "content": "India economic growth update",
            "url": None,
            "created_at": datetime.now(timezone.utc),
            "language": "en",
            "metadata": {"feed": "test"},
        }
    )

    row = database_module.cursor.execute(
        "SELECT COUNT(*) FROM narrative_events WHERE event_id = ?",
        ("evt-1",)
    ).fetchone()

    assert row[0] == 1


def test_insert_event_stamps_current_tenant_when_multi_tenant_enabled(monkeypatch):
    base_dir = Path("tests_artifacts") / f"database_tenant_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("MULTI_TENANT", "true")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    from app.services.tenant_context import TenantScope

    database_module = importlib.reload(database_module)
    database_module.init_db()

    with TenantScope("tenant-acme"):
        database_module.insert_event(
            {
                "event_id": "evt-tenant",
                "fingerprint": "fp-tenant",
                "platform": "rss",
                "source": "Tenant Source",
                "community": "news",
                "author": None,
                "title": "Tenant Event",
                "content": "Tenant scoped content",
                "url": None,
                "created_at": datetime.now(timezone.utc),
                "language": "en",
                "metadata": {"feed": "test"},
            }
        )

    row = database_module.cursor.execute(
        "SELECT tenant_id FROM narrative_events WHERE event_id = ?",
        ("evt-tenant",),
    ).fetchone()

    assert row[0] == "tenant-acme"


def test_init_db_skips_no_sqlite_migrations_for_0010_or_0017(monkeypatch):
    base_dir = Path("tests_artifacts") / f"database_migrations_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module

    database_module = importlib.reload(database_module)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        database_module.init_db()

    messages = [str(item.message) for item in caught]
    assert not any("Migration 0010 skipped on SQLite" in message for message in messages)
    assert not any("Migration 0017 skipped on SQLite" in message for message in messages)


def test_init_db_fails_closed_when_multi_tenant_schema_is_incomplete(monkeypatch):
    base_dir = Path("tests_artifacts") / f"database_incomplete_tenant_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    db_path = base_dir / "test.db"

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    cursor.execute(
        "INSERT INTO schema_meta (key, value) VALUES ('schema_version', '33')"
    )
    cursor.execute(
        """
        CREATE TABLE narrative_events (
            event_id TEXT PRIMARY KEY,
            content TEXT,
            tenant_id TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("MULTI_TENANT", "true")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module

    database_module = importlib.reload(database_module)

    try:
        database_module.init_db()
        assert False, "Expected multi-tenant schema validation to fail"
    except RuntimeError as exc:
        assert "generated_narratives.tenant_id" in str(exc)
