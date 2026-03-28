"""Purge worker — enforces DATA_RETENTION_DAYS TTL policy.

Runs in a background thread and purges expired rows from narrative_events,
dead_letter_queue, and audit_log on a configurable interval (default 1 hour).
The worker logs a summary after every purge cycle and respects graceful
shutdown via a threading.Event.
"""
import threading
import time

from app.config.settings import get_settings
from app.services.logger import get_logger
from app.storage.retention_repository import run_all_purges

logger = get_logger("purge_worker")

# How often (in seconds) the purge cycle runs. Overridable via env if needed.
_DEFAULT_INTERVAL_SECONDS = 3600

# Campaign detection runs every N purge cycles (~6h at the default 1h interval)
_CAMPAIGN_DETECT_EVERY_N_CYCLES = 6


def run_purge_loop(stop_event: threading.Event, interval: int = _DEFAULT_INTERVAL_SECONDS) -> None:
    """Run the purge loop until stop_event is set."""
    settings = get_settings()
    logger.info(
        "purge_worker started retention_days=%d interval_seconds=%d",
        settings.data_retention_days,
        interval,
    )
    cycle = 0
    while not stop_event.is_set():
        cycle += 1

        try:
            summary = run_all_purges()
            total = sum(summary.values())
            logger.info("purge_cycle_complete total_deleted=%d breakdown=%s", total, summary)
        except Exception as exc:
            logger.warning("purge_cycle_error error=%s", exc)

        try:
            from app.services.approval_queue import expire_stale_formats

            expired_count = expire_stale_formats()
            if expired_count:
                logger.info("approval_expiry_complete expired=%d", expired_count)
        except Exception as exc:
            logger.debug("approval_expiry skipped: %s", exc)

        # Evaluate response effectiveness for deployments old enough for measurement
        try:
            from app.services.response_effectiveness import evaluate_pending_deployments
            eff_result = evaluate_pending_deployments()
            if eff_result.get("evaluated", 0) > 0:
                logger.info("response_effectiveness_evaluation result=%s", eff_result)
        except Exception as exc:
            logger.debug("response_effectiveness_evaluation skipped: %s", exc)

        # Campaign detection — runs every 6 cycles (~6h at default interval)
        if cycle % _CAMPAIGN_DETECT_EVERY_N_CYCLES == 0:
            try:
                from app.intelligence.narrative_campaigns import run_campaign_analysis
                camp_result = run_campaign_analysis(days_back=30)
                logger.info(
                    "campaign_detection_complete campaigns=%d active=%d emerging=%d critical=%d",
                    camp_result.get("campaigns_detected", 0),
                    camp_result.get("active", 0),
                    camp_result.get("emerging", 0),
                    camp_result.get("critical_campaigns", 0),
                )
            except Exception as exc:
                logger.debug("campaign_detection skipped: %s", exc)

            # Ontology relationship inference — runs alongside campaign detection
            try:
                from app.ontology.relationship_inference import run_inference
                from app.storage.db_provider import connect, return_connection
                _inf_conn = connect()
                try:
                    with _inf_conn.cursor() as _inf_cur:
                        inf_result = run_inference(_inf_cur)
                    _inf_conn.commit()
                    logger.info("ontology_inference_complete result=%s", inf_result)
                finally:
                    return_connection(_inf_conn)
            except Exception as exc:
                logger.debug("ontology_inference skipped: %s", exc)

        stop_event.wait(timeout=interval)
    logger.info("purge_worker stopped")


def start_purge_worker(interval: int = _DEFAULT_INTERVAL_SECONDS) -> tuple[threading.Thread, threading.Event]:
    """Start the purge worker in a daemon thread.

    Returns (thread, stop_event) so the caller can signal shutdown.
    """
    stop_event = threading.Event()
    thread = threading.Thread(
        target=run_purge_loop,
        args=(stop_event, interval),
        name="purge-worker",
        daemon=True,
    )
    thread.start()
    return thread, stop_event
