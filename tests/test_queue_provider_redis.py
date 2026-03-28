import importlib
import json
from datetime import datetime, timedelta, timezone

import pytest


def _redis_client(monkeypatch):
    redis = pytest.importorskip("redis")
    redis_url = "redis://localhost:6379/15"

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("QUEUE_BACKEND", "redis")
    monkeypatch.setenv("QUEUE_REDIS_URL", redis_url)

    from app.config import settings as settings_module
    import app.services.queue_provider as queue_provider_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)
    queue_provider_module = importlib.reload(queue_provider_module)

    try:
        client = redis.from_url(redis_url, decode_responses=True)
        client.ping()
    except Exception as exc:
        pytest.skip(f"real Redis not available at {redis_url}: {exc}")

    provider = queue_provider_module.get_queue_provider()
    provider.clear()
    return provider, client


@pytest.mark.redis
def test_redis_publish_reserve_ack_roundtrip(monkeypatch):
    provider, client = _redis_client(monkeypatch)

    provider.publish("raw", {"content": "queued"})
    reserved = provider.reserve("raw")

    assert reserved is not None
    payload, receipt = reserved
    assert payload["content"] == "queued"
    assert provider.ack("raw", receipt) is True
    assert client.llen("narrative_os:raw:processing") == 0


@pytest.mark.redis
def test_redis_unacked_item_stays_in_processing(monkeypatch):
    provider, client = _redis_client(monkeypatch)

    provider.publish("raw", {"content": "queued"})
    reserved = provider.reserve("raw")

    assert reserved is not None
    assert client.llen("narrative_os:raw") == 0
    assert client.llen("narrative_os:raw:processing") == 1


@pytest.mark.redis
def test_redis_requeue_expired_moves_item_back(monkeypatch):
    provider, client = _redis_client(monkeypatch)

    provider.publish("raw", {"content": "stale"})
    reserved = provider.reserve("raw")
    assert reserved is not None
    _, receipt = reserved

    item = client.lrange("narrative_os:raw:processing", 0, -1)[0]
    envelope = json.loads(item)
    envelope["reserved_at"] = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat()
    client.lrem("narrative_os:raw:processing", 1, item)
    client.lpush("narrative_os:raw:processing", json.dumps(envelope))

    assert provider.requeue_expired("raw", timeout_seconds=120) == 1
    assert provider.ack("raw", receipt) is False
    reserved_again = provider.reserve("raw")
    assert reserved_again is not None
    payload, _ = reserved_again
    assert payload["content"] == "stale"


@pytest.mark.redis
def test_redis_reserve_empty_queue_returns_none(monkeypatch):
    provider, _ = _redis_client(monkeypatch)
    assert provider.reserve("raw") is None


@pytest.mark.redis
def test_redis_ack_wrong_receipt_returns_false(monkeypatch):
    provider, client = _redis_client(monkeypatch)

    provider.publish("raw", {"content": "queued"})
    assert provider.reserve("raw") is not None
    assert provider.ack("raw", "wrong-receipt") is False
    assert client.llen("narrative_os:raw:processing") == 1


@pytest.mark.redis
def test_redis_two_reservations_get_distinct_items(monkeypatch):
    provider, _ = _redis_client(monkeypatch)

    provider.publish("raw", {"content": "first"})
    provider.publish("raw", {"content": "second"})

    first = provider.reserve("raw")
    second = provider.reserve("raw")

    assert first is not None and second is not None
    assert first[0]["content"] != second[0]["content"]
    assert first[1] != second[1]
