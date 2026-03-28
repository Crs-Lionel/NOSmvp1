import importlib
from pathlib import Path
from uuid import uuid4
import types


def test_sqlite_queue_backend_is_durable(monkeypatch):
    base_dir = Path("tests_artifacts") / f"queue_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("QUEUE_BACKEND", "sqlite")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module

    database_module = importlib.reload(database_module)
    database_module.init_db()

    import app.services.event_bus as event_bus_module

    event_bus_module = importlib.reload(event_bus_module)
    event_bus_module.clear_all_queues()
    event_bus_module.publish_raw({"content": "queued"})

    assert event_bus_module.consume_raw()["content"] == "queued"
    assert event_bus_module.consume_raw() is None


def test_sqlite_queue_backend_stamps_tenant_metadata(monkeypatch):
    base_dir = Path("tests_artifacts") / f"queue_tenant_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("QUEUE_BACKEND", "sqlite")
    monkeypatch.setenv("MULTI_TENANT", "true")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.services.queue_provider as queue_provider_module
    import app.storage.database as database_module
    from app.services.tenant_context import TenantScope

    queue_provider_module = importlib.reload(queue_provider_module)
    database_module = importlib.reload(database_module)
    database_module.init_db()

    provider = queue_provider_module.get_queue_provider()
    with TenantScope("tenant-a"):
        provider.publish("raw", {"content": "queued"})

    row = database_module.cursor.execute(
        "SELECT queue_name, tenant_id, payload FROM event_queue"
    ).fetchone()
    assert row["queue_name"] == "raw"
    assert row["tenant_id"] == "tenant-a"

    event = provider.consume("raw")
    assert event["content"] == "queued"
    assert event["tenant_id"] == "tenant-a"


def test_redis_queue_backend_uses_redis_client(monkeypatch):
    class FakeRedisClient:
        def __init__(self):
            self.data = {}
            self.leases = {}

        def rpush(self, name, payload):
            self.data.setdefault(name, []).append(payload)

        def lpop(self, name):
            queue = self.data.get(name, [])
            if not queue:
                return None
            return queue.pop(0)

        def delete(self, *names):
            for name in names:
                self.data.pop(name, None)

        def llen(self, name):
            return len(self.data.get(name, []))

        def rpoplpush(self, source, destination):
            queue = self.data.get(source, [])
            if not queue:
                return None
            item = queue.pop()
            self.data.setdefault(destination, []).insert(0, item)
            return item

        def lpush(self, name, payload):
            self.data.setdefault(name, []).insert(0, payload)

        def lrem(self, name, count, payload):
            queue = self.data.get(name, [])
            removed = 0
            new_queue = []
            for item in queue:
                if removed < count and item == payload:
                    removed += 1
                    continue
                new_queue.append(item)
            self.data[name] = new_queue
            return removed

        def lrange(self, name, start, end):
            queue = list(self.data.get(name, []))
            if end == -1:
                return queue[start:]
            return queue[start:end + 1]

        def set(self, name, value, nx=False, ex=None):
            if nx and name in self.leases:
                return False
            self.leases[name] = {"value": value, "ttl": ex}
            return True

        def get(self, name):
            lease = self.leases.get(name)
            return None if lease is None else lease["value"]

        def expire(self, name, ttl):
            if name not in self.leases:
                return False
            self.leases[name]["ttl"] = ttl
            return True

        def ttl(self, name):
            lease = self.leases.get(name)
            return -1 if lease is None else lease["ttl"]

        def scan_iter(self, match=None):
            yield from list(self.leases.keys())

    fake_client = FakeRedisClient()
    fake_redis_module = types.SimpleNamespace(from_url=lambda *args, **kwargs: fake_client)

    monkeypatch.setenv("QUEUE_BACKEND", "redis")
    monkeypatch.setenv("QUEUE_REDIS_URL", "redis://localhost:6379/0")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)
    monkeypatch.setitem(__import__("sys").modules, "redis", fake_redis_module)

    import app.services.queue_provider as queue_provider_module

    queue_provider_module = importlib.reload(queue_provider_module)
    provider = queue_provider_module.get_queue_provider()
    provider.clear()
    provider.publish("raw", {"content": "queued"})

    assert provider.depth()["raw"] == 1
    assert provider.consume("raw")["content"] == "queued"
    provider.publish("raw", {"content": "reserved"})
    reserved = provider.reserve("raw")
    assert reserved is not None
    payload, receipt = reserved
    assert payload["content"] == "reserved"
    assert provider.ack("raw", receipt) is True
    assert provider.claim_worker("clean_worker")["claimed"] is True
    assert provider.refresh_worker_claim("clean_worker")["claimed"] is True
    assert "clean_worker" in provider.lease_state()
