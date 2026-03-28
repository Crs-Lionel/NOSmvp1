import threading


class _DeadThread:
    def is_alive(self):
        return False


class _StopAfterOneWait:
    def __init__(self):
        self._wait_calls = 0

    def is_set(self):
        return self._wait_calls > 0

    def wait(self, timeout=None):
        self._wait_calls += 1
        return True


def test_watchdog_opens_restart_fuse(monkeypatch):
    import app.workers.run_workers as manager

    events = []

    monkeypatch.setattr(manager, "_MAX_RESTARTS_PER_HOUR", 0)
    monkeypatch.setattr(manager, "_publish_restart_alert", lambda worker_name, restart_count: events.append((worker_name, restart_count)))
    monkeypatch.setattr(manager, "_spawn_worker", lambda name, stop_event: (_ for _ in ()).throw(AssertionError("should not restart once fused")))
    monkeypatch.setattr(
        manager,
        "record_worker_heartbeat",
        lambda **kwargs: events.append(("heartbeat", kwargs["worker_name"], kwargs["status"], kwargs["metadata"]["restart_fuse_open"])),
    )

    manager._watchdog(
        {"clean_worker": _DeadThread()},
        {"clean_worker": threading.Event()},
        _StopAfterOneWait(),
    )

    assert ("clean_worker", 1) in events
    assert ("heartbeat", "clean_worker", "degraded", True) in events
