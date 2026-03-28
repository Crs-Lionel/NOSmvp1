import importlib
from pathlib import Path
from uuid import uuid4

import pytest


def _setup_redis_pipeline(monkeypatch):
    redis = pytest.importorskip("redis")
    base_dir = Path("tests_artifacts") / f"redis_pipeline_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    redis_url = "redis://localhost:6379/15"

    try:
        client = redis.from_url(redis_url, decode_responses=True)
        client.ping()
    except Exception as exc:
        pytest.skip(f"real Redis not available at {redis_url}: {exc}")

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("QUEUE_BACKEND", "redis")
    monkeypatch.setenv("QUEUE_REDIS_URL", redis_url)

    from app.config import settings as settings_module
    import app.storage.database as database_module
    import app.services.event_bus as event_bus_module
    import app.services.queue_provider as queue_provider_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)
    database_module = importlib.reload(database_module)
    queue_provider_module = importlib.reload(queue_provider_module)
    event_bus_module = importlib.reload(event_bus_module)

    database_module.init_db()
    queue_provider_module.get_queue_provider().clear()
    return database_module, event_bus_module, queue_provider_module


@pytest.mark.redis
def test_redis_queue_end_to_end_pipeline(monkeypatch):
    database_module, event_bus_module, queue_provider_module = _setup_redis_pipeline(monkeypatch)

    from app.workers.clean_worker import process_next_event as clean_once
    from app.workers.dedup_worker import process_next_event as dedup_once
    from app.workers.embedding_worker import _drain_batch, _process_batch

    event_bus_module.publish_raw(
        {
            "event_id": "redis-e2e-1",
            "content": "India economic policy discussion",
            "metadata": {},
            "platform": "web",
            "source": "redis-test",
        }
    )

    assert clean_once() is True
    assert dedup_once() is True

    batch = _drain_batch()
    assert len(batch) == 1
    assert _process_batch(batch) == 1

    row = database_module.get_connection().execute(
        "SELECT event_id, content, source FROM narrative_events WHERE event_id = ?",
        ("redis-e2e-1",),
    ).fetchone()

    assert row is not None
    assert row["event_id"] == "redis-e2e-1"
    assert "economic policy discussion" in row["content"]
    assert row["source"] == "redis-test"

    provider = queue_provider_module.get_queue_provider()
    for queue_name in ("raw", "clean", "filter"):
        assert provider.requeue_expired(queue_name, timeout_seconds=0) == 0

    client = provider._client
    assert client.llen("narrative_os:raw:processing") == 0
    assert client.llen("narrative_os:clean:processing") == 0
    assert client.llen("narrative_os:filter:processing") == 0
