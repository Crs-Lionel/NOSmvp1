"""Worker lifecycle manager.

Upgrades:
  - Auto-restart: a watchdog thread monitors all worker threads and restarts
    any that have died unexpectedly (daemon threads that exit signal a crash)
  - Restart cooldown: 5s before restarting a dead worker to avoid tight loops
  - Restart counter tracked in worker state heartbeat
  - Graceful shutdown: stop_event signals watchdog to exit cleanly
"""

import time
from threading import Thread, Event
from typing import Dict

from app.workers.clean_worker import run_clean_worker
from app.workers.dedup_worker import run_dedup_worker
from app.workers.embedding_worker import run_embedding_worker
from app.workers.purge_worker import start_purge_worker

from app.config.settings import get_settings
from app.services.logger import get_logger
from app.services.queue_provider import get_queue_provider
from app.storage.worker_state_repository import record_worker_heartbeat

logger = get_logger("worker_manager")

_WORKER_FUNCS = {
    "clean_worker": run_clean_worker,
    "dedup_worker": run_dedup_worker,
    "embedding_worker": run_embedding_worker,
}

_RESTART_COOLDOWN = 5.0   # seconds before restarting a dead thread
_WATCHDOG_INTERVAL = 10.0
_MAX_RESTARTS_PER_HOUR = 10
_RESTART_WINDOW_SECONDS = 3600.0
_THREAD_JOIN_TIMEOUT = 5.0
_REAPER_INTERVAL_SECONDS = 30.0
_REAPER_TIMEOUT_SECONDS = 120

# Module-level state
_purge_stop_event: Event | None = None
_purge_thread: Thread | None = None
_reaper_stop_event: Event | None = None
_reaper_thread: Thread | None = None
_watchdog_stop_event: Event | None = None
_watchdog_thread: Thread | None = None
_worker_threads: Dict[str, Thread] = {}
_worker_stop_events: Dict[str, Event] = {}


def _spawn_worker(name: str, stop_event: Event) -> Thread:
    """Spawn a daemon thread for the named worker and return it."""
    t = Thread(target=_WORKER_FUNCS[name], args=(stop_event,), name=name, daemon=True)
    t.start()
    return t


def _publish_restart_alert(worker_name: str, restart_count: int) -> None:
    try:
        from app.services.monitoring import publish_alerts

        publish_alerts()
    except Exception:
        logger.warning("Failed to publish restart alert for %s", worker_name, exc_info=True)

    logger.error(
        "Worker %s exceeded restart fuse (%d restarts in the last hour) and will remain stopped",
        worker_name,
        restart_count,
    )


def _watchdog(threads: Dict[str, Thread], worker_stop_events: Dict[str, Event], stop_event: Event) -> None:
    """Monitor worker threads and restart any that have died."""
    restart_timestamps: Dict[str, list[float]] = {name: [] for name in threads}
    fused_workers: set[str] = set()

    while not stop_event.is_set():
        for name, thread in list(threads.items()):
            if name in fused_workers:
                continue
            if not thread.is_alive():
                now = time.monotonic()
                restart_history = [
                    ts for ts in restart_timestamps[name]
                    if now - ts <= _RESTART_WINDOW_SECONDS
                ]
                restart_history.append(now)
                restart_timestamps[name] = restart_history

                if len(restart_history) > _MAX_RESTARTS_PER_HOUR:
                    fused_workers.add(name)
                    _publish_restart_alert(name, len(restart_history))
                    try:
                        record_worker_heartbeat(
                            worker_name=name,
                            worker_kind="thread",
                            queue_backend=get_settings().queue_backend,
                            status="degraded",
                            metadata={
                                "restart_fuse_open": True,
                                "restart_count_last_hour": len(restart_history),
                            },
                        )
                    except Exception:
                        logger.warning("Failed to record fused heartbeat for worker %s", name)
                    continue

                logger.warning(
                    "Worker %s died — restarting (attempt #%d)",
                    name, len(restart_history),
                )
                time.sleep(_RESTART_COOLDOWN)
                new_thread = _spawn_worker(name, worker_stop_events[name])
                threads[name] = new_thread
                try:
                    record_worker_heartbeat(
                        worker_name=name,
                        worker_kind="thread",
                        queue_backend=get_settings().queue_backend,
                        status="healthy",
                        metadata={
                            "restarted": True,
                            "restart_count": len(restart_history),
                        },
                    )
                except Exception:
                    logger.warning("Failed to record heartbeat for restarted worker %s", name)
                logger.info("Worker %s restarted successfully", name)

        stop_event.wait(timeout=_WATCHDOG_INTERVAL)


def _run_reaper(stop_event: Event) -> None:
    logger.info(
        "Queue reaper started (timeout=%ds, interval=%ds)",
        _REAPER_TIMEOUT_SECONDS,
        _REAPER_INTERVAL_SECONDS,
    )
    while not stop_event.is_set():
        try:
            provider = get_queue_provider()
            for queue_name in ("raw", "clean", "filter"):
                requeued = provider.requeue_expired(
                    queue_name,
                    timeout_seconds=_REAPER_TIMEOUT_SECONDS,
                )
                if requeued > 0:
                    logger.warning(
                        "Reaper requeued %d stale item(s) from %s:processing",
                        requeued,
                        queue_name,
                    )
        except Exception:
            logger.exception("Reaper error")
        stop_event.wait(timeout=_REAPER_INTERVAL_SECONDS)
    logger.info("Queue reaper stopped")


def start_workers():
    global _purge_stop_event, _purge_thread, _reaper_stop_event, _reaper_thread, _watchdog_stop_event, _watchdog_thread, _worker_threads, _worker_stop_events

    settings = get_settings()
    queue_provider = get_queue_provider()
    threads: Dict[str, Thread] = {}
    worker_stop_events: Dict[str, Event] = {}

    for name in _WORKER_FUNCS:
        worker_stop_events[name] = Event()
        t = _spawn_worker(name, worker_stop_events[name])
        threads[name] = t
        claim_result = queue_provider.claim_worker(name, ttl_seconds=30)
        record_worker_heartbeat(
            worker_name=name,
            worker_kind="thread",
            queue_backend=settings.queue_backend,
            status="healthy" if claim_result.get("claimed", True) else "degraded",
            metadata={"thread_name": name, "claim": claim_result},
        )
        logger.info("%s started", name)

    # Purge worker
    _purge_thread, _purge_stop_event = start_purge_worker()
    record_worker_heartbeat(
        worker_name="purge_worker",
        worker_kind="thread",
        queue_backend=settings.queue_backend,
        status="healthy",
        metadata={"thread_name": "purge-worker", "interval_seconds": 3600},
    )
    logger.info("purge_worker started")

    _reaper_stop_event = Event()
    _reaper_thread = Thread(
        target=_run_reaper,
        args=(_reaper_stop_event,),
        name="queue_reaper",
        daemon=True,
    )
    _reaper_thread.start()
    logger.info("queue_reaper started")

    # Watchdog thread — auto-restarts dead workers
    _watchdog_stop_event = Event()
    _watchdog_thread = Thread(
        target=_watchdog,
        args=(threads, worker_stop_events, _watchdog_stop_event),
        name="worker_watchdog",
        daemon=True,
    )
    _watchdog_thread.start()
    _worker_threads = threads
    _worker_stop_events = worker_stop_events
    logger.info("Worker watchdog started — monitoring %d threads", len(threads))

    logger.info("All workers started")
    return list(threads.keys()) + ["purge_worker"]


def stop_workers(worker_names: list):
    global _purge_stop_event, _purge_thread, _reaper_stop_event, _reaper_thread, _watchdog_stop_event, _watchdog_thread, _worker_threads, _worker_stop_events

    # Stop watchdog first so it doesn't restart workers we're stopping
    if _watchdog_stop_event is not None:
        _watchdog_stop_event.set()
    if _watchdog_thread is not None:
        _watchdog_thread.join(timeout=_THREAD_JOIN_TIMEOUT)
        _watchdog_thread = None
    _watchdog_stop_event = None

    queue_provider = get_queue_provider()
    for name in worker_names:
        if name != "purge_worker":
            stop_event = _worker_stop_events.get(name)
            if stop_event is not None:
                stop_event.set()
            try:
                queue_provider.release_worker(name)
            except Exception:
                logger.warning("Failed to release worker lock for %s", name)
            thread = _worker_threads.get(name)
            if thread is not None:
                thread.join(timeout=_THREAD_JOIN_TIMEOUT)

    if _purge_stop_event is not None:
        _purge_stop_event.set()
    if _purge_thread is not None:
        _purge_thread.join(timeout=_THREAD_JOIN_TIMEOUT)
        _purge_thread = None
    _purge_stop_event = None

    if _reaper_stop_event is not None:
        _reaper_stop_event.set()
    if _reaper_thread is not None:
        _reaper_thread.join(timeout=_THREAD_JOIN_TIMEOUT)
        _reaper_thread = None
    _reaper_stop_event = None

    _worker_threads = {}
    _worker_stop_events = {}

    logger.info("Workers stopped")
