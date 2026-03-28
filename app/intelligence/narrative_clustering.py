"""Narrative clustering — groups activity texts into thematic clusters.

Uses HDBSCAN on sentence embeddings for density-based clustering.
Falls back to simple batched grouping if HDBSCAN or embeddings are unavailable.

HDBSCAN advantages over KMeans:
  - No need to specify k upfront
  - Handles noise/outliers natively (label -1)
  - Works well with varying cluster sizes
"""

from __future__ import annotations

from typing import Dict, List

from app.services.logger import get_logger

logger = get_logger("narrative_clustering")


def cluster_narratives(texts: List[str], n_clusters: int = 5) -> Dict[int, List[str]]:
    """Cluster narrative texts into thematic groups.

    Args:
        texts:      Raw activity texts to cluster.
        n_clusters: Hint for maximum clusters (used in fallback only).

    Returns:
        Dict mapping cluster_id (int) → list of texts in that cluster.
        Noise points (HDBSCAN label -1) are grouped under cluster -1.
    """
    if not texts:
        return {}

    # Clean and deduplicate empty strings
    from app.processors.clean_text import normalize_text
    texts = [normalize_text(t) for t in texts if t and str(t).strip()]
    if not texts:
        return {}

    # Too few texts — put everything in one cluster
    if len(texts) < 3:
        return {0: texts}

    try:
        return _hdbscan_cluster(texts)
    except Exception as exc:
        logger.debug("HDBSCAN clustering failed (%s) — using fallback", exc)
        return _fallback_cluster(texts, n_clusters)


def _hdbscan_cluster(texts: List[str]) -> Dict[int, List[str]]:
    """Embedding + HDBSCAN clustering."""
    import hdbscan as hdbscan_lib
    from app.services.embedding_service import embed_texts

    embeddings = embed_texts(texts)
    if embeddings is None or len(embeddings) == 0:
        raise ValueError("embed_texts returned empty result")

    import numpy as np
    emb_array = np.array(embeddings)
    norms = np.linalg.norm(emb_array, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb_array = emb_array / norms

    min_cluster = min(3, max(2, len(texts) // 10))
    model = hdbscan_lib.HDBSCAN(
        min_cluster_size=min_cluster,
        metric="euclidean",
        cluster_selection_method="eom",
    )
    labels = model.fit_predict(emb_array)

    clusters: Dict[int, List[str]] = {}
    for i, label in enumerate(labels):
        clusters.setdefault(int(label), []).append(texts[i])

    n_real = sum(1 for k in clusters if k != -1)
    logger.info(
        "HDBSCAN: %d texts → %d clusters (%d noise points)",
        len(texts), n_real, len(clusters.get(-1, [])),
    )
    return clusters


def _fallback_cluster(texts: List[str], n_clusters: int) -> Dict[int, List[str]]:
    """Simple sequential batching when HDBSCAN/embeddings are unavailable."""
    n = min(n_clusters, len(texts))
    batch_size = max(1, len(texts) // n)
    clusters: Dict[int, List[str]] = {}
    for i, text in enumerate(texts):
        cluster_id = min(i // batch_size, n - 1)
        clusters.setdefault(cluster_id, []).append(text)
    logger.debug("Fallback clustering: %d texts → %d batches", len(texts), len(clusters))
    return clusters
