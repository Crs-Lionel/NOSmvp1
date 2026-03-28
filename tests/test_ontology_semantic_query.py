"""Tests for app/ontology/semantic_query.py

Covers text-fallback search, hybrid_search filters, get_emerging_narratives,
and the cosine similarity helper — all without requiring sentence-transformers.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from tests.conftest import PGCompatCursor


@pytest.fixture()
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE ont_narratives (
            id TEXT PRIMARY KEY,
            label TEXT,
            risk_level TEXT DEFAULT 'LOW',
            nti_score REAL DEFAULT 0,
            post_count INTEGER DEFAULT 0,
            platforms TEXT,
            first_seen TEXT,
            last_seen TEXT,
            tenant_id TEXT DEFAULT 'default',
            updated_at TEXT
        );
        CREATE TABLE ont_relationships (
            id TEXT PRIMARY KEY,
            from_id TEXT,
            from_type TEXT,
            to_id TEXT,
            to_type TEXT,
            rel_type TEXT,
            strength REAL DEFAULT 1.0,
            source TEXT,
            evidence TEXT,
            observed_at TEXT,
            tenant_id TEXT DEFAULT 'default',
            created_at TEXT,
            updated_at TEXT
        );
        CREATE TABLE ont_psych_vectors (
            id TEXT PRIMARY KEY,
            vector_type TEXT,
            label TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_platforms (
            id TEXT PRIMARY KEY,
            platform_name TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
    """)
    conn.commit()
    return conn


@pytest.fixture()
def cur(db):
    return PGCompatCursor(db.cursor(), connection=db)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _ago_iso(hours: int):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def _seed_narrative(db, nid, label, risk="LOW", nti=20.0, platforms=None):
    db.execute(
        "INSERT INTO ont_narratives (id, label, risk_level, nti_score, platforms, updated_at) VALUES (?,?,?,?,?,?)",
        (nid, label, risk, nti, platforms or "twitter", _now_iso()),
    )
    db.commit()


# ── _cosine_similarity ─────────────────────────────────────────────────────────

class TestCosineSimilarity:
    def test_identical_vectors(self):
        from app.ontology.semantic_query import _cosine_similarity
        v = [1.0, 0.0, 0.0]
        assert _cosine_similarity(v, v) == pytest.approx(1.0)

    def test_orthogonal_vectors(self):
        from app.ontology.semantic_query import _cosine_similarity
        assert _cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    def test_zero_vector_returns_zero(self):
        from app.ontology.semantic_query import _cosine_similarity
        assert _cosine_similarity([0.0, 0.0], [1.0, 0.0]) == pytest.approx(0.0)

    def test_opposite_vectors(self):
        from app.ontology.semantic_query import _cosine_similarity
        assert _cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)


# ── search_narratives_semantic (text fallback path) ────────────────────────────

class TestSearchNarrativesSemantic:
    def test_empty_db_returns_empty(self, cur):
        from app.ontology.semantic_query import search_narratives_semantic
        with patch("app.ontology.semantic_query._get_embedding", return_value=None):
            results = search_narratives_semantic(cur, "election fraud")
        assert results == []

    def test_text_fallback_matches_keyword(self, db, cur):
        from app.ontology.semantic_query import search_narratives_semantic
        _seed_narrative(db, "n1", "Election fraud narrative spreads online", risk="HIGH", nti=70.0)
        _seed_narrative(db, "n2", "Vaccine hesitancy campaign detected", risk="MEDIUM", nti=45.0)
        with patch("app.ontology.semantic_query._get_embedding", return_value=None):
            results = search_narratives_semantic(cur, "election fraud")
        assert any("election" in r.get("label", "").lower() for r in results)

    def test_returns_dict_list(self, db, cur):
        from app.ontology.semantic_query import search_narratives_semantic
        _seed_narrative(db, "n1", "Protest narrative", risk="HIGH", nti=65.0)
        with patch("app.ontology.semantic_query._get_embedding", return_value=None):
            results = search_narratives_semantic(cur, "protest")
        for r in results:
            assert isinstance(r, dict)
            assert "id" in r or "label" in r


# ── hybrid_search ──────────────────────────────────────────────────────────────

class TestHybridSearch:
    def test_risk_filter(self, db, cur):
        from app.ontology.semantic_query import hybrid_search
        _seed_narrative(db, "n_high", "High risk disinformation", risk="HIGH", nti=70.0)
        _seed_narrative(db, "n_low", "Low risk rumor", risk="LOW", nti=15.0)
        with patch("app.ontology.semantic_query._get_embedding", return_value=None):
            results = hybrid_search(cur, "disinformation", filters={"risk_level": "HIGH"})
        assert all(r.get("risk_level") == "HIGH" for r in results)

    def test_top_k_respected(self, db, cur):
        from app.ontology.semantic_query import hybrid_search
        for i in range(10):
            _seed_narrative(db, f"n{i}", f"Narrative {i} propaganda disinformation")
        with patch("app.ontology.semantic_query._get_embedding", return_value=None):
            results = hybrid_search(cur, "propaganda", top_k=3)
        assert len(results) <= 3

    def test_empty_query_returns_something_or_empty(self, db, cur):
        from app.ontology.semantic_query import hybrid_search
        _seed_narrative(db, "n1", "Test narrative")
        with patch("app.ontology.semantic_query._get_embedding", return_value=None):
            results = hybrid_search(cur, "")
        assert isinstance(results, list)


# ── get_emerging_narratives ────────────────────────────────────────────────────

class TestGetEmergingNarratives:
    def test_empty_db_returns_empty(self, cur):
        from app.ontology.semantic_query import get_emerging_narratives
        results = get_emerging_narratives(cur, hours=24)
        assert results == []

    def test_recent_spreads_on_edge_included(self, db, cur):
        from app.ontology.semantic_query import get_emerging_narratives
        _seed_narrative(db, "n1", "Breaking disinformation", risk="HIGH", nti=72.0)
        rel_id = hashlib.md5(b"n1|twitter_plat|SPREADS_ON").hexdigest()
        db.execute(
            """INSERT INTO ont_relationships
               (id, from_id, from_type, to_id, to_type, rel_type, observed_at, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (rel_id, "n1", "NARRATIVE", "twitter_plat", "PLATFORM", "SPREADS_ON", _now_iso(), _now_iso(), _now_iso()),
        )
        db.commit()
        results = get_emerging_narratives(cur, hours=24, limit=10)
        assert any(r.get("id") == "n1" for r in results)

    def test_old_edge_excluded(self, db, cur):
        from app.ontology.semantic_query import get_emerging_narratives
        _seed_narrative(db, "n_old", "Old narrative", risk="LOW", nti=20.0)
        rel_id = hashlib.md5(b"n_old|twitter_plat|SPREADS_ON").hexdigest()
        db.execute(
            """INSERT INTO ont_relationships
               (id, from_id, from_type, to_id, to_type, rel_type, observed_at, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (rel_id, "n_old", "NARRATIVE", "twitter_plat", "PLATFORM", "SPREADS_ON", _ago_iso(48), _ago_iso(48), _ago_iso(48)),
        )
        db.commit()
        results = get_emerging_narratives(cur, hours=24, limit=10)
        assert not any(r.get("id") == "n_old" for r in results)
