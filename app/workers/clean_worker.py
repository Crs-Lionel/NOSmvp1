"""Clean worker — normalizes raw queue events before dedup stage.

Upgrades:
  - Per-run metrics (processed / failed / dead-lettered) reported in heartbeat
  - Exponential backoff on consecutive failures (capped at 30s) — prevents crash-loop
  - Graceful recovery: consecutive errors tracked, logged with context
"""

import threading
import time
from app.services.event_bus import ack_raw, publish_clean, reserve_raw
from app.processors.clean_text import normalize_text
from app.services.logger import get_logger
from app.services.worker_runtime import WorkerHeartbeat
from app.storage.dead_letter_repository import record_dead_letter

logger = get_logger("clean_worker")
heartbeat = WorkerHeartbeat("clean_worker")

_MAX_BACKOFF = 30.0
_BASE_BACKOFF = 0.5


def process_next_event() -> bool:
    reserved = reserve_raw()
    if reserved is None:
        return False
    event, msg_id = reserved
    try:
        cleaned_event = dict(event)
        cleaned_event["content"] = normalize_text(event.get("content", ""))
        publish_clean(cleaned_event)
        ack_raw(msg_id)
    except Exception as exc:
        record_dead_letter("raw", event, str(exc), "clean_worker")
        raise
    return True


def run_clean_worker(stop_event: threading.Event | None = None):
    logger.info("Clean worker started")
    processed = failed = 0
    consecutive_errors = 0

    stop_event = stop_event or threading.Event()

    while not stop_event.is_set():
        try:
            heartbeat.beat(metadata={
                "stage": "polling",
                "processed": processed,
                "failed": failed,
            })

            if not process_next_event():
                consecutive_errors = 0
                stop_event.wait(timeout=0.1)
                continue

            processed += 1
            consecutive_errors = 0
            heartbeat.beat(metadata={"stage": "processed", "processed": processed})

        except Exception:
            failed += 1
            consecutive_errors += 1
            heartbeat.beat(status="degraded", metadata={
                "stage": "error",
                "consecutive_errors": consecutive_errors,
                "failed": failed,
            })
            logger.exception("Clean worker error (consecutive=%d)", consecutive_errors)
            # Exponential backoff: 0.5s, 1s, 2s, 4s … capped at 30s
            backoff = min(_MAX_BACKOFF, _BASE_BACKOFF * (2 ** min(consecutive_errors - 1, 6)))
            stop_event.wait(timeout=backoff)

    logger.info("Clean worker stopped")
