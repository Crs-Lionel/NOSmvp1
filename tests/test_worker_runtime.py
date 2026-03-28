from pathlib import Path
from uuid import uuid4

from app.storage import database as database_module
from app.storage.worker_state_repository import get_worker_state_by_name


def test_worker_heartbeat_updates_state(monkeypatch):
    base_dir = Path("tests_artifacts") / f"worker_runtime_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module
    from app.services.worker_runtime import WorkerHeartbeat

    settings_module.get_settings.cache_clear()
    database_module.conn = None
    database_module._conn_signature = None
    database_module.init_db()

    heartbeat = WorkerHeartbeat("clean_worker", interval_seconds=0)
    heartbeat.beat(status="healthy", metadata={"stage": "polling"})

    state = get_worker_state_by_name("clean_worker")
    assert state is not None
    assert state["status"] == "healthy"
    assert state["metadata"]["stage"] == "polling"


def test_worker_heartbeat_degrades_when_claim_refresh_fails(monkeypatch):
    base_dir = Path("tests_artifacts") / f"worker_runtime_claim_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module
    from app.services.worker_runtime import WorkerHeartbeat
    import app.services.worker_runtime as worker_runtime_module

    class FakeQueueProvider:
        def refresh_worker_claim(self, worker_name, ttl_seconds=30):
            return {"claimed": False, "worker_name": worker_name, "expires_in": ttl_seconds}

    settings_module.get_settings.cache_clear()
    database_module.reset_connection()
    database_module.init_db()
    monkeypatch.setattr(worker_runtime_module, "get_queue_provider", lambda: FakeQueueProvider())

    heartbeat = WorkerHeartbeat("clean_worker", interval_seconds=0)
    heartbeat.beat(status="healthy", metadata={"stage": "polling"})

    state = get_worker_state_by_name("clean_worker")
    assert state["status"] == "degraded"
