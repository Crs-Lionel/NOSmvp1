"""Tests for narrative_clustering — output contract, fallback, edge cases."""

from unittest.mock import patch, MagicMock

import pytest

from app.intelligence.narrative_clustering import (
    cluster_narratives,
    _fallback_cluster,
)


def _mock_normalize(text: str) -> str:
    """Passthrough stand-in for normalize_text."""
    return text.strip()


# ── Edge cases ─────────────────────────────────────────────────────────────────

def test_empty_list_returns_empty_dict():
    with patch("app.intelligence.narrative_clustering.cluster_narratives.__wrapped__", None, create=True):
        result = cluster_narratives([])
    assert result == {}


def test_all_empty_strings_returns_empty_dict():
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(["", "   ", ""])
    assert result == {}


def test_single_text_returns_one_cluster():
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(["Election fraud is happening"])
    assert 0 in result
    assert len(result[0]) == 1


def test_two_texts_returns_one_cluster():
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(["Text A", "Text B"])
    assert len(result) == 1
    total = sum(len(v) for v in result.values())
    assert total == 2


# ── Return type contract ───────────────────────────────────────────────────────

def test_returns_dict():
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(["A", "B", "C", "D", "E"])
    assert isinstance(result, dict)


def test_keys_are_ints():
    texts = [f"Text number {i}" for i in range(5)]
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(texts)
    for k in result:
        assert isinstance(k, int)


def test_values_are_lists_of_strings():
    texts = [f"Narrative text {i}" for i in range(5)]
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(texts)
    for v in result.values():
        assert isinstance(v, list)
        for item in v:
            assert isinstance(item, str)


def test_all_texts_accounted_for():
    """No texts should be lost — union of all clusters equals input."""
    texts = [f"Story about topic {i}" for i in range(10)]
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        result = cluster_narratives(texts)
    found = [t for cluster in result.values() for t in cluster]
    assert sorted(found) == sorted(texts)


# ── Fallback clustering ────────────────────────────────────────────────────────

def test_fallback_cluster_covers_all_texts():
    texts = [f"text {i}" for i in range(20)]
    result = _fallback_cluster(texts, n_clusters=5)
    found = [t for v in result.values() for t in v]
    assert sorted(found) == sorted(texts)


def test_fallback_cluster_max_clusters_respected():
    texts = [f"text {i}" for i in range(20)]
    result = _fallback_cluster(texts, n_clusters=4)
    assert max(result.keys()) < 4


def test_fallback_cluster_single_text():
    result = _fallback_cluster(["only one"], n_clusters=3)
    assert len(result) == 1
    assert "only one" in result[0]


def test_fallback_cluster_more_clusters_than_texts():
    texts = ["a", "b"]
    result = _fallback_cluster(texts, n_clusters=10)
    found = [t for v in result.values() for t in v]
    assert sorted(found) == sorted(texts)


# ── HDBSCAN fallback on error ──────────────────────────────────────────────────

def test_falls_back_when_hdbscan_raises():
    """If HDBSCAN raises, cluster_narratives must fall back and not crash."""
    texts = [f"Narrative topic {i}" for i in range(6)]
    with patch("app.processors.clean_text.normalize_text", side_effect=_mock_normalize):
        with patch("app.intelligence.narrative_clustering._hdbscan_cluster",
                   side_effect=RuntimeError("hdbscan unavailable")):
            result = cluster_narratives(texts, n_clusters=3)

    assert isinstance(result, dict)
    found = [t for v in result.values() for t in v]
    assert sorted(found) == sorted(texts)
