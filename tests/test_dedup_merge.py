"""Tests for deduplicate.py — both legacy API and new merge API."""

import numpy as np
import pytest
from unittest.mock import patch


# ── Legacy API tests ──────────────────────────────────────────────────────────

def _identical_embeds(texts):
    """All texts get the same vector → all are duplicates."""
    return [np.array([1.0, 0.0, 0.0]) for _ in texts]


def _distinct_embeds(texts):
    """Each text gets a unique orthogonal vector → no duplicates."""
    vecs = []
    for i in range(len(texts)):
        v = np.zeros(max(len(texts), 3))
        v[i % len(v)] = 1.0
        vecs.append(v)
    return vecs


@patch("app.processors.deduplicate.embed_texts", side_effect=_identical_embeds)
def test_remove_duplicates_all_identical(mock_embed):
    from app.processors.deduplicate import remove_duplicate_texts
    texts = ["same text", "same text copy", "same text again"]
    result = remove_duplicate_texts(texts)
    assert len(result) == 1


@patch("app.processors.deduplicate.embed_texts", side_effect=_distinct_embeds)
def test_remove_duplicates_all_distinct(mock_embed):
    from app.processors.deduplicate import remove_duplicate_texts
    texts = ["alpha", "beta", "gamma", "delta"]
    result = remove_duplicate_texts(texts)
    assert len(result) == 4


def test_remove_duplicates_empty():
    from app.processors.deduplicate import remove_duplicate_texts
    assert remove_duplicate_texts([]) == []


# ── Merge API tests ───────────────────────────────────────────────────────────

def _similar_embeds(texts):
    """Texts 0,1,2 are similar; text 3 is different."""
    similar = np.array([1.0, 0.001, 0.0], dtype=np.float32)
    different = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    return [similar if i < 3 else different for i in range(len(texts))]


@patch("app.processors.deduplicate.embed_texts", side_effect=_similar_embeds)
def test_merge_groups_similar_events(mock_embed):
    from app.processors.deduplicate import merge_duplicate_events
    events = [
        {"event_id": "e1", "source": "reuters", "platform": "rss",
         "title": "India story", "content": "Content A", "url": "http://reuters.com/1"},
        {"event_id": "e2", "source": "bbc", "platform": "rss",
         "title": "India story", "content": "Content B", "url": "http://bbc.com/1"},
        {"event_id": "e3", "source": "aljazeera", "platform": "rss",
         "title": "India story", "content": "Content C", "url": "http://aljazeera.com/1"},
        {"event_id": "e4", "source": "reddit", "platform": "reddit",
         "title": "Different topic", "content": "Unrelated content", "url": "http://reddit.com/1"},
    ]
    merged = merge_duplicate_events(events)
    # 3 similar → 1 merged + 1 different = 2 total
    assert len(merged) == 2


@patch("app.processors.deduplicate.embed_texts", side_effect=_similar_embeds)
def test_merge_preserves_all_sources(mock_embed):
    from app.processors.deduplicate import merge_duplicate_events
    events = [
        {"event_id": "e1", "source": "reuters", "platform": "rss",
         "title": "Story", "content": "Content A long enough to be representative", "url": "http://a.com"},
        {"event_id": "e2", "source": "bbc", "platform": "rss",
         "title": "Story", "content": "Content B", "url": "http://b.com"},
        {"event_id": "e3", "source": "cnn", "platform": "web",
         "title": "Story", "content": "Content C", "url": "http://c.com"},
        {"event_id": "e4", "source": "unique", "platform": "other",
         "title": "Different", "content": "Different content here", "url": "http://d.com"},
    ]
    merged = merge_duplicate_events(events)
    similar_group = next(
        (e for e in merged if e.get("merged_count", 1) > 1), None
    )
    assert similar_group is not None
    assert similar_group["merged_count"] == 3
    assert len(similar_group["merged_sources"]) == 3


def test_merge_single_event():
    from app.processors.deduplicate import merge_duplicate_events
    events = [{"event_id": "e1", "source": "test", "title": "T", "content": "C"}]
    result = merge_duplicate_events(events)
    assert len(result) == 1
    assert result[0]["event_id"] == "e1"


def test_merge_empty():
    from app.processors.deduplicate import merge_duplicate_events
    assert merge_duplicate_events([]) == []


def test_merge_skips_when_hash_mode_active(monkeypatch):
    import app.processors.deduplicate as deduplicate_module

    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "hash")
    deduplicate_module = __import__("importlib").reload(deduplicate_module)
    monkeypatch.setattr(deduplicate_module, "semantic_embeddings_active", lambda: False)
    events = [
        {"event_id": "e1", "source": "rss", "title": "A", "content": "alpha"},
        {"event_id": "e2", "source": "rss", "title": "A", "content": "alpha"},
    ]

    result = deduplicate_module.merge_duplicate_events(events)

    assert result == events
