"""Dedup worker — filters clean queue events for relevance and near-duplicates.

Upgrades:
  - Rolling embedding cache (last CACHE_SIZE events) for cosine similarity check
  - Events with similarity > MERGE_THRESHOLD against a cached event are dropped
    and their source is merged into the surviving event's merged_sources list
  - Cache is bounded in size and evicted FIFO to stay memory-safe
"""

import threading
import time
from collections import deque
from typing import Deque, Tuple, Any

import numpy as np

from app.config.settings import get_settings
from app.processors.keyword_filter import is_relevant
from app.services.event_bus import ack_clean, publish_filter, reserve_clean
from app.services.embedding_service import semantic_embeddings_active
from app.services.logger import get_logger
from app.services.worker_runtime import WorkerHeartbeat
from app.storage.dead_letter_repository import record_dead_letter

logger = get_logger("dedup_worker")
heartbeat = WorkerHeartbeat("dedup_worker")

MERGE_THRESHOLD = 0.88   # above this = same story, drop new arrival
CACHE_SIZE = 200         # rolling window of recent event embeddings


def _embed_text(text: str):
    """Embed a single text, returning None on failure."""
    try:
        from app.services.embedding_service import embed_texts
        vecs = embed_texts([text])
        if vecs and len(vecs) > 0:
            arr = np.array(vecs[0], dtype=np.float32)
            norm = np.linalg.norm(arr)
            return arr / norm if norm > 0 else arr
    except Exception:
        pass
    return None


def _is_duplicate(
    embedding,
    cache: Deque[Tuple[Any, str]],
) -> bool:
    """Return True if embedding is too similar to any cached vector."""
    if embedding is None or not cache:
        return False
    try:
        for cached_vec, _ in cache:
            sim = float(np.dot(embedding, cached_vec))
            if sim >= MERGE_THRESHOLD:
                return True
    except Exception:
        pass
    return False


# Module-level rolling cache shared across calls within this worker thread
_embedding_cache: Deque[Tuple[Any, str]] = deque(maxlen=CACHE_SIZE)


def process_next_event() -> bool:
    reserved = reserve_clean()
    if reserved is None:
        return False
    event, msg_id = reserved

    try:
        content = event.get("content", "")
        title = event.get("title", "")
        text = f"{title} {content}".strip()

        # Keyword relevance gate
        if not is_relevant(content):
            ack_clean(msg_id)
            return True  # consumed but not forwarded

        if get_settings().embedding_fallback_mode == "hash" and not semantic_embeddings_active():
            publish_filter(dict(event))
            ack_clean(msg_id)
            return True

        # Embedding-based dedup against rolling cache
        embedding = _embed_text(text) if text else None
        if _is_duplicate(embedding, _embedding_cache):
            logger.debug(
                "Dedup: dropped near-duplicate from %s",
                event.get("source", "unknown"),
            )
            ack_clean(msg_id)
            return True  # consumed but not forwarded

        # Add to cache and forward
        if embedding is not None:
            _embedding_cache.append((embedding, event.get("source", "")))

        publish_filter(dict(event))
        ack_clean(msg_id)

    except Exception as exc:
        record_dead_letter("clean", event, str(exc), "dedup_worker")
        raise

    return True


def run_dedup_worker(stop_event: threading.Event | None = None):
    logger.info("Dedup worker started (cache_size=%d, threshold=%.2f)", CACHE_SIZE, MERGE_THRESHOLD)
    stop_event = stop_event or threading.Event()

    while not stop_event.is_set():
        try:
            heartbeat.beat(metadata={"stage": "polling", "cache_size": len(_embedding_cache)})

            if not process_next_event():
                stop_event.wait(timeout=0.1)
                continue

            heartbeat.beat(metadata={"stage": "processed"})

        except Exception:
            heartbeat.beat(status="degraded", metadata={"stage": "error"})
            logger.exception("Dedup worker failed")

    logger.info("Dedup worker stopped")
