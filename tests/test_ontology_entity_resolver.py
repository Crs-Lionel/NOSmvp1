"""Tests for app/ontology/entity_resolver.py

Covers the tiered resolution logic:
  Tier 1 — exact canonical match
  Tier 2 — alias match
  Tier 2b — handle lookup
  Tier 3a — embedding cosine (mocked)
  Tier 3b — bigram fallback
  Tier 4 — create new actor

Note: resolve_actor() returns (actor_id, canonical_name, is_new) — a 3-tuple.
"""
from __future__ import annotations

import json
import sqlite3
from unittest.mock import patch

import pytest

from tests.conftest import PGCompatCursor


@pytest.fixture(autouse=True)
def clear_embedding_cache():
    """Ensure module-level embedding cache is empty between tests."""
    import app.ontology.entity_resolver as er
    er._EMBEDDING_CACHE.clear()
    er._EMBED_MODEL = None
    yield
    er._EMBEDDING_CACHE.clear()
    er._EMBED_MODEL = None


@pytest.fixture()
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS _init (id INTEGER PRIMARY KEY);
    """)
    conn.executescript("""
        CREATE TABLE ont_actors (
            id TEXT PRIMARY KEY,
            canonical TEXT NOT NULL,
            canonical_name TEXT,
            actor_type TEXT DEFAULT 'UNKNOWN',
            aliases TEXT DEFAULT '[]',
            platforms TEXT DEFAULT '[]',
            risk_score REAL DEFAULT 0,
            cib_ratio REAL DEFAULT 0,
            platform_spread INTEGER DEFAULT 0,
            appearance_count INTEGER DEFAULT 0,
            first_seen TEXT,
            last_seen TEXT,
            created_at TEXT,
            updated_at TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_actor_handles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            handle TEXT NOT NULL,
            confidence REAL DEFAULT 1.0,
            UNIQUE(platform, handle)
        );
        CREATE TABLE ont_actor_embeddings (
            actor_id TEXT PRIMARY KEY,
            canonical_name TEXT,
            embedding TEXT,
            model_name TEXT DEFAULT 'all-MiniLM-L6-v2'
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
            tenant_id TEXT DEFAULT 'default',
            created_at TEXT,
            updated_at TEXT
        );
        CREATE TABLE ont_objects (
            id TEXT PRIMARY KEY,
            object_type TEXT,
            label TEXT,
            tenant_id TEXT DEFAULT 'default',
            metadata TEXT
        );
    """)
    conn.commit()
    return conn


@pytest.fixture()
def cur(db):
    return PGCompatCursor(db.cursor(), connection=db)


def _insert_actor(db, actor_id, canonical, aliases=None):
    db.execute(
        "INSERT INTO ont_actors (id, canonical, canonical_name, aliases) VALUES (?,?,?,?)",
        (actor_id, canonical, canonical, json.dumps(aliases or [])),
    )
    db.commit()


class TestExactCanonicalMatch:
    def test_resolves_exact_name(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        _insert_actor(db, "actor_bjp", "BJP")
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("BJP", cur)
        assert actor_id == "actor_bjp"
        assert is_new is False

    def test_case_insensitive_canonical(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        _insert_actor(db, "actor_bjp", "BJP")
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("bjp", cur)
        assert actor_id == "actor_bjp"
        assert is_new is False


class TestAliasMatch:
    def test_resolves_alias(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        db.execute(
            "INSERT INTO ont_actors (id, canonical, canonical_name, aliases) VALUES (?,?,?,?)",
            ("actor_modi", "Narendra Modi", "Narendra Modi", json.dumps(["PM Modi", "Modi"])),
        )
        db.commit()
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("PM Modi", cur)
        assert actor_id == "actor_modi"
        assert is_new is False


class TestHandleLookup:
    def test_resolves_at_handle(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        _insert_actor(db, "actor_xyz", "XYZ News")
        db.execute(
            "INSERT INTO ont_actor_handles (actor_id, platform, handle) VALUES (?,?,?)",
            ("actor_xyz", "twitter", "xyznews"),
        )
        db.commit()
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("@xyznews", cur)
        assert actor_id == "actor_xyz"
        assert is_new is False


class TestBigramFallback:
    def test_high_bigram_overlap(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        _insert_actor(db, "actor_congress", "Indian National Congress")
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("National Congress India", cur)
        assert actor_id == "actor_congress"
        assert is_new is False

    def test_low_overlap_creates_new(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        _insert_actor(db, "actor_a", "Completely Unrelated Entity Alpha")
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("Foo Bar Baz", cur)
        assert is_new is True
        assert actor_id != "actor_a"


class TestCreateNewActor:
    def test_creates_actor_for_novel_name(self, db, cur):
        from app.ontology.entity_resolver import resolve_actor
        with patch("app.ontology.entity_resolver._get_embed_model", return_value=None):
            actor_id, canonical, is_new = resolve_actor("Brand New Unknown Actor 12345", cur)
        db.commit()
        assert is_new is True
        assert isinstance(actor_id, str) and len(actor_id) > 0
        row = db.execute("SELECT * FROM ont_actors WHERE id=?", (actor_id,)).fetchone()
        assert row is not None


class TestEmbeddingCosineMatch:
    def test_embedding_match_preferred_over_bigram(self, db, cur):
        """When embedding model is available and returns high-similarity, it wins over bigram."""
        from app.ontology.entity_resolver import resolve_actor

        _insert_actor(db, "actor_target", "Target Organization")
        mock_embedding = [0.9, 0.1, 0.0, 0.0]
        db.execute(
            "INSERT INTO ont_actor_embeddings (actor_id, canonical_name, embedding) VALUES (?,?,?)",
            ("actor_target", "Target Organization", json.dumps(mock_embedding)),
        )
        db.commit()

        class _Vec(list):
            """List with .tolist() so _embed_name can call vec.tolist()."""
            def tolist(self): return list(self)

        mock_model = type("MockModel", (), {
            # encode([name]) must return something where [0].tolist() gives the embedding
            "encode": lambda self, text, **kw: [_Vec(mock_embedding)],
        })()

        with patch("app.ontology.entity_resolver._get_embed_model", return_value=mock_model):
            actor_id, canonical, is_new = resolve_actor("Target Org", cur)

        assert actor_id == "actor_target"
        assert is_new is False
