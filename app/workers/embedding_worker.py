"""Embedding worker — embeds filtered events and persists them to storage.

Upgrades:
  - Batch drain: pulls up to BATCH_SIZE events per cycle → single embed_texts() call
    (sentence-transformers is 10-20x faster in batches than one-by-one)
  - Fixed entity extraction field: event_id not id
  - Per-run metrics (processed / batches / failed) in heartbeat
  - Exponential backoff on consecutive failures
"""

import threading
import time
from datetime import datetime, timezone
from typing import List, Dict, Any

from app.services.event_bus import ack_filter, reserve_filter
from app.services.embedding_service import embed_texts
from app.services.normalizer import normalize_event
from app.storage.database import insert_event
from app.services.logger import get_logger
from app.services.worker_runtime import WorkerHeartbeat
from app.storage.dead_letter_repository import record_dead_letter

logger = get_logger("embedding_worker")
heartbeat = WorkerHeartbeat("embedding_worker")

BATCH_SIZE = 16          # drain up to 16 events per cycle
_MAX_BACKOFF = 30.0
_BASE_BACKOFF = 0.5


def _prepare_event_for_insert(event: Dict[str, Any], embedding: Any) -> Dict[str, Any]:
    metadata = dict(event.get("metadata") or {})
    if embedding is not None:
        metadata["embedding"] = embedding

    created_at = event.get("created_at") or datetime.now(timezone.utc).isoformat()
    normalized = normalize_event(
        platform=event.get("platform") or "unknown",
        source=event.get("source") or "filter_queue",
        author=event.get("author"),
        content=event.get("content", ""),
        url=event.get("url"),
        created_at=created_at,
        title=event.get("title"),
        community=event.get("community"),
        language=event.get("language"),
        metadata=metadata,
    )

    if event.get("event_id"):
        normalized["event_id"] = event["event_id"]
    if event.get("fingerprint"):
        normalized["fingerprint"] = event["fingerprint"]
    if "analysis" in event:
        normalized["analysis"] = event.get("analysis")
    if "legacy_narrative_id" in event:
        normalized["legacy_narrative_id"] = event.get("legacy_narrative_id")
    return normalized


def _drain_batch() -> List[tuple[Dict[str, Any], str]]:
    """Drain up to BATCH_SIZE events from the filter queue."""
    batch = []
    for _ in range(BATCH_SIZE):
        reserved = reserve_filter()
        if reserved is None:
            break
        event, msg_id = reserved
        batch.append((dict(event), msg_id))
    return batch


def _process_batch(batch: List[tuple[Dict[str, Any], str]]) -> int:
    """Embed + insert a batch of events. Returns count successfully processed."""
    if not batch:
        return 0

    events = [event for event, _ in batch]
    texts = [e.get("content", "") for e in events]
    try:
        embeddings = embed_texts(texts)
    except Exception as exc:
        logger.warning("Batch embed failed (%d events): %s", len(batch), exc)
        # Fall back: process individually
        embeddings = [None] * len(batch)

    count = 0
    for (event, msg_id), embedding in zip(batch, embeddings):
        try:
            enriched = _prepare_event_for_insert(event, embedding)
            insert_event(enriched)

            # Entity extraction — best-effort, never block main path
            _extract_entities(enriched)
            ack_filter(msg_id)
            count += 1
        except Exception as exc:
            record_dead_letter("filter", event, str(exc), "embedding_worker")
            logger.warning("Embedding worker dropped event %s: %s", event.get("event_id"), exc)

    return count


def _extract_entities(event: Dict[str, Any]) -> None:
    """Extract and store named entities for this event. Silently no-ops on any failure."""
    try:
        from app.services.entity_extractor import extract_entities
        from app.storage.entity_repository import store_entities_for_event

        content = event.get("content", "")
        if not content:
            return

        entities = extract_entities(content)
        if entities:
            store_entities_for_event(
                event_id=event.get("event_id", ""),   # fixed: was event.get("id")
                entities=entities,
                event_time=event.get("created_at"),
            )
    except Exception as exc:
        logger.debug("Entity extraction skipped for %s: %s", event.get("event_id"), exc)


def run_embedding_worker(stop_event: threading.Event | None = None):
    logger.info("Embedding worker started (batch_size=%d)", BATCH_SIZE)
    processed = batches = failed = 0
    consecutive_errors = 0
    stop_event = stop_event or threading.Event()

    while not stop_event.is_set():
        try:
            heartbeat.beat(metadata={
                "stage": "polling",
                "processed": processed,
                "batches": batches,
                "failed": failed,
            })

            batch = _drain_batch()
            if not batch:
                consecutive_errors = 0
                stop_event.wait(timeout=0.1)
                continue

            n = _process_batch(batch)
            processed += n
            batches += 1
            consecutive_errors = 0
            heartbeat.beat(metadata={
                "stage": "processed",
                "processed": processed,
                "batches": batches,
                "last_batch_size": len(batch),
            })

        except Exception:
            failed += 1
            consecutive_errors += 1
            heartbeat.beat(status="degraded", metadata={
                "stage": "error",
                "consecutive_errors": consecutive_errors,
                "failed": failed,
            })
            logger.exception("Embedding worker error (consecutive=%d)", consecutive_errors)
            backoff = min(_MAX_BACKOFF, _BASE_BACKOFF * (2 ** min(consecutive_errors - 1, 6)))
            stop_event.wait(timeout=backoff)

    logger.info("Embedding worker stopped")
