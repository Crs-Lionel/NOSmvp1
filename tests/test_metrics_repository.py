import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.services.tenant_context import TenantScope


def test_system_metrics_reflect_activity(monkeypatch):
    base_dir = Path("tests_artifacts") / f"metrics_{uuid4().hex}"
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
            "event_id": "evt-metrics",
            "fingerprint": "fp-metrics",
            "platform": "rss",
            "source": "Metrics Feed",
            "community": "news",
            "author": "author",
            "title": "Metrics Title",
            "content": "Metrics Content",
            "url": "https://example.com",
            "created_at": datetime.now(timezone.utc),
            "language": "en",
            "analysis": '{"risk":"low"}',
            "metadata": {},
        }
    )

    import app.storage.metrics_repository as metrics_module
    metrics_module = importlib.reload(metrics_module)

    metrics = metrics_module.get_system_metrics()

    assert metrics["activity_rows"] == 1
    assert metrics["event_rows"] == 1
    assert metrics["classified_rows"] == 1
    assert metrics["unclassified_rows"] == 0
    assert metrics["sources"] == 1


def test_system_metrics_are_tenant_scoped_when_multi_tenant_enabled(monkeypatch):
    base_dir = Path("tests_artifacts") / f"metrics_tenant_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("MULTI_TENANT", "true")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()

    with TenantScope("tenant-a"):
        database_module.insert_event(
            {
                "event_id": "evt-metrics-a",
                "fingerprint": "fp-metrics-a",
                "platform": "rss",
                "source": "Tenant A Feed",
                "community": "news",
                "author": "author-a",
                "title": "Tenant A Title",
                "content": "Tenant A Content",
                "url": "https://example.com/a",
                "created_at": datetime.now(timezone.utc),
                "language": "en",
                "analysis": '{"risk":"low"}',
                "metadata": {},
            }
        )

    with TenantScope("tenant-b"):
        database_module.insert_event(
            {
                "event_id": "evt-metrics-b",
                "fingerprint": "fp-metrics-b",
                "platform": "rss",
                "source": "Tenant B Feed",
                "community": "news",
                "author": "author-b",
                "title": "Tenant B Title",
                "content": "Tenant B Content",
                "url": "https://example.com/b",
                "created_at": datetime.now(timezone.utc),
                "language": "en",
                "analysis": '{"risk":"low"}',
                "metadata": {},
            }
        )

    import app.storage.metrics_repository as metrics_module
    metrics_module = importlib.reload(metrics_module)

    with TenantScope("tenant-a"):
        metrics = metrics_module.get_system_metrics()
        breakdown = metrics_module.get_source_breakdown(limit=10)

    assert metrics["activity_rows"] == 1
    assert metrics["event_rows"] == 1
    assert metrics["sources"] == 1
    assert list(breakdown["source"]) == ["Tenant A Feed"]
