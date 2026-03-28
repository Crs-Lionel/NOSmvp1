"""Deduplication processor.

Two modes:
  1. remove_duplicate_texts(texts) - drops exact/near-duplicate strings,
                                     returns unique texts only (legacy API).
  2. merge_duplicate_events(events) - smarter: groups near-duplicate events
                                     (cosine > MERGE_THRESHOLD) and merges
                                     their source references instead of
                                     discarding them. Returns merged event list.

Thresholds:
  DROP_THRESHOLD  = 0.85 - original drop threshold (legacy)
  MERGE_THRESHOLD = 0.88 - above this, merge sources (keep richest event)
  CLONE_THRESHOLD = 0.97 - near-identical: keep highest-authority version only
"""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from app.config.settings import get_settings
from app.services.embedding_service import embed_texts, semantic_embeddings_active
from app.services.logger import get_logger

DROP_THRESHOLD = 0.85
MERGE_THRESHOLD = 0.88
CLONE_THRESHOLD = 0.97

logger = get_logger("deduplicate")


def find_duplicates(embeddings, threshold=DROP_THRESHOLD):
    duplicates = set()
    sim_matrix = cosine_similarity(embeddings)
    for i in range(len(sim_matrix)):
        for j in range(i + 1, len(sim_matrix)):
            if sim_matrix[i][j] > threshold:
                duplicates.add(j)
    return duplicates


def remove_duplicate_texts(texts: List[str]) -> List[str]:
    if len(texts) == 0:
        return []
    embeddings = embed_texts(texts)
    embeddings = np.array(embeddings)
    duplicates = find_duplicates(embeddings)
    return [text for i, text in enumerate(texts) if i not in duplicates]


def merge_duplicate_events(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group near-duplicate events and merge their source metadata."""
    if len(events) < 2:
        return events

    if get_settings().embedding_fallback_mode == "hash" and not semantic_embeddings_active():
        logger.warning(
            "Dedup semantic merge skipped because EMBEDDING_FALLBACK_MODE=hash is active"
        )
        return events

    texts = [f"{e.get('title', '')} {e.get('content', '')}".strip() for e in events]
    try:
        embeddings = np.array(embed_texts(texts))
    except Exception as exc:
        logger.warning("Dedup semantic merge skipped after embedding failure: %s", exc)
        return events

    sim_matrix = cosine_similarity(embeddings)
    n = len(events)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        px, py = find(x), find(y)
        if px != py:
            parent[px] = py

    for i in range(n):
        for j in range(i + 1, n):
            if sim_matrix[i][j] >= MERGE_THRESHOLD:
                union(i, j)

    clusters: Dict[int, List[int]] = {}
    for i in range(n):
        root = find(i)
        clusters.setdefault(root, []).append(i)

    merged: List[Dict[str, Any]] = []
    for indices in clusters.values():
        if len(indices) == 1:
            merged.append(events[indices[0]])
            continue

        best_idx = max(
            indices,
            key=lambda i: len(events[i].get("content") or "") + len(events[i].get("title") or ""),
        )
        representative = dict(events[best_idx])

        all_sources = []
        all_urls = []
        for i in indices:
            src = events[i].get("source") or events[i].get("platform", "unknown")
            url = events[i].get("url")
            if src and src not in all_sources:
                all_sources.append(src)
            if url and url not in all_urls:
                all_urls.append(url)

        representative["merged_sources"] = all_sources
        representative["merged_urls"] = all_urls
        representative["merged_count"] = len(indices)

        max_sim = (
            max(
                sim_matrix[indices[i]][indices[j]]
                for i in range(len(indices))
                for j in range(i + 1, len(indices))
            )
            if len(indices) > 1
            else 0.0
        )
        if max_sim >= CLONE_THRESHOLD:
            representative["has_clones"] = True

        merged.append(representative)

    return merged
