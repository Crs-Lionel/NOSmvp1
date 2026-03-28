"""Tests for purge_worker — start/stop lifecycle."""
import threading
import time
from pathlib import Path
from uuid import uuid4


def _setup(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATA_RETENTION_DAYS", "90")


def test_start_purge_worker_returns_thread_and_stop_event(monkeypatch):
    _setup(monkeypatch, "purge_start")

    from app.config import settings as settings_module
    from app.storage import database as db_module

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    from app.workers.purge_worker import start_purge_worker

    thread, stop_event = start_purge_worker(interval=3600)

    assert isinstance(thread, threading.Thread)
    assert isinstance(stop_event, threading.Event)
    assert thread.is_alive()
    assert thread.daemon is True

    # Signal shutdown and verify the thread exits
    stop_event.set()
    thread.join(timeout=3)
    assert not thread.is_alive()


def test_purge_loop_runs_and_can_be_stopped(monkeypatch):
    _setup(monkeypatch, "purge_loop")

    from app.config import settings as settings_module
    from app.storage import database as db_module

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    from app.workers.purge_worker import start_purge_worker

    # Use a very short interval so we can observe at least one cycle
    thread, stop_event = start_purge_worker(interval=1)

    # Give the worker time to complete one cycle
    time.sleep(0.2)
    assert thread.is_alive()

    stop_event.set()
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_purge_loop_expires_stale_formats(monkeypatch):
    from app.workers import purge_worker as purge_worker_module

    calls = []

    class StopAfterOneCycle:
        def __init__(self):
            self.done = False

        def is_set(self):
            return self.done

        def wait(self, timeout=0):
            self.done = True
            return True

    monkeypatch.setattr(purge_worker_module, "run_all_purges", lambda: {"narrative_events": 0})
    monkeypatch.setattr(
        purge_worker_module,
        "get_settings",
        lambda: type("Settings", (), {"data_retention_days": 90})(),
    )

    import app.services.approval_queue as approval_queue_module

    monkeypatch.setattr(
        approval_queue_module,
        "expire_stale_formats",
        lambda: calls.append("expired") or 2,
    )

    purge_worker_module.run_purge_loop(StopAfterOneCycle(), interval=0)

    assert calls == ["expired"]
