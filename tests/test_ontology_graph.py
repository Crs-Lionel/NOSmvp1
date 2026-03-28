"""Tests for app/ontology/graph.py

Covers the major query functions using an in-memory SQLite DB seeded
with the full ontology schema (matching what production migrations create).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from tests.conftest import PGCompatCursor


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def db():
    """In-memory SQLite with full ontology schema."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE ont_actors (
            id TEXT PRIMARY KEY,
            canonical TEXT,
            canonical_name TEXT,
            actor_type TEXT DEFAULT 'UNKNOWN',
            risk_score REAL DEFAULT 0,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_narratives (
            id TEXT PRIMARY KEY,
            label TEXT,
            risk_level TEXT DEFAULT 'LOW',
            nti_score REAL,
            post_count INTEGER DEFAULT 0,
            platforms TEXT,
            last_seen TEXT,
            tenant_id TEXT DEFAULT 'default',
            updated_at TEXT
        );
        CREATE TABLE ont_locations (
            id TEXT PRIMARY KEY,
            name TEXT,
            country_code TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_psych_vectors (
            id TEXT PRIMARY KEY,
            vector_type TEXT,
            label TEXT,
            description TEXT,
            narrative_count INTEGER DEFAULT 0,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_campaigns (
            id TEXT PRIMARY KEY,
            label TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_platforms (
            id TEXT PRIMARY KEY,
            platform_name TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_content (
            id TEXT PRIMARY KEY,
            content_type TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_actions (
            id TEXT PRIMARY KEY,
            action_type TEXT,
            narrative_id TEXT,
            channel TEXT,
            content_format TEXT,
            status TEXT DEFAULT 'PENDING',
            outcome TEXT DEFAULT 'UNKNOWN',
            nti_at_action REAL,
            nti_72h_post REAL,
            nti_delta REAL,
            deployment_id TEXT,
            post_url TEXT,
            reach_estimate INTEGER DEFAULT 0,
            deployed_at TEXT,
            created_at TEXT,
            updated_at TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_events (
            id TEXT PRIMARY KEY,
            event_type TEXT,
            title TEXT,
            location_id TEXT,
            occurred_at TEXT,
            source_url TEXT,
            source TEXT DEFAULT 'gdelt',
            confidence REAL DEFAULT 1.0,
            gdelt_event_code TEXT,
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
        CREATE TABLE ont_objects (
            id TEXT PRIMARY KEY,
            object_type TEXT,
            label TEXT,
            tenant_id TEXT DEFAULT 'default',
            metadata TEXT
        );
    """)
    return conn


@pytest.fixture()
def cur(db):
    """PGCompatCursor wrapping a fresh cursor from db."""
    return PGCompatCursor(db.cursor(), connection=db)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _seed_narrative(db, narr_id="narr1", risk="HIGH", nti=65.0):
    db.execute(
        "INSERT INTO ont_narratives (id, label, risk_level, nti_score, updated_at) VALUES (?,?,?,?,?)",
        (narr_id, f"Test narrative {narr_id}", risk, nti, _now()),
    )
    db.commit()


def _seed_actor(db, actor_id="actor1", name="Bad Actor"):
    db.execute(
        "INSERT INTO ont_actors (id, canonical, canonical_name) VALUES (?,?,?)",
        (actor_id, name, name),
    )
    db.commit()


# ── get_graph_stats ────────────────────────────────────────────────────────────

class TestGetGraphStats:
    def test_empty_db_returns_zeros(self, cur):
        from app.ontology.graph import get_graph_stats
        stats = get_graph_stats(cur)
        assert isinstance(stats, dict)
        assert stats.get("total_narratives", 0) == 0
        assert stats.get("total_actors", 0) == 0

    def test_counts_seeded_rows(self, db, cur):
        from app.ontology.graph import get_graph_stats
        _seed_narrative(db, "n1")
        _seed_narrative(db, "n2")
        _seed_actor(db, "a1")
        stats = get_graph_stats(cur)
        assert stats.get("total_narratives", 0) == 2
        assert stats.get("total_actors", 0) == 1

    def test_tenant_isolation(self, db, cur):
        from app.ontology.graph import get_graph_stats
        db.execute(
            "INSERT INTO ont_narratives (id, label, risk_level, nti_score, tenant_id, updated_at) VALUES (?,?,?,?,?,?)",
            ("other_narr", "Other tenant narrative", "LOW", 10.0, "other_tenant", _now()),
        )
        db.commit()
        _seed_narrative(db, "my_narr")
        stats = get_graph_stats(cur, tenant_id="default")
        assert stats.get("total_narratives", 0) == 1


# ── get_narrative_emotions ─────────────────────────────────────────────────────

class TestGetNarrativeEmotions:
    def test_returns_empty_for_unknown_narrative(self, cur):
        from app.ontology.graph import get_narrative_emotions
        result = get_narrative_emotions(cur, "nonexistent")
        assert result == []

    def test_returns_evokes_edges(self, db, cur):
        from app.ontology.graph import get_narrative_emotions
        _seed_narrative(db, "n1")
        db.execute(
            "INSERT INTO ont_psych_vectors (id, vector_type, label) VALUES (?,?,?)",
            ("fear_vec", "FEAR", "Fear"),
        )
        db.execute(
            """INSERT INTO ont_relationships
               (id, from_id, from_type, to_id, to_type, rel_type, observed_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            ("r1", "n1", "NARRATIVE", "fear_vec", "PSYCH_VECTOR", "EVOKES", None, _now()),
        )
        db.commit()
        emotions = get_narrative_emotions(cur, "n1")
        assert len(emotions) >= 1
        assert any(e.get("vector_type") == "FEAR" for e in emotions)


# ── get_location_narratives ────────────────────────────────────────────────────

class TestGetLocationNarratives:
    def test_returns_empty_for_unknown_location(self, cur):
        from app.ontology.graph import get_location_narratives
        result = get_location_narratives(cur, "Neverland")
        assert result == []

    def test_returns_narratives_via_observed_in(self, db, cur):
        import hashlib
        from app.ontology.graph import get_location_narratives
        _seed_narrative(db, "n1")
        # get_location_narratives hashes location_name to find loc_id
        loc_id = hashlib.md5("india".encode()).hexdigest()
        db.execute(
            "INSERT INTO ont_locations (id, name, country_code) VALUES (?,?,?)",
            (loc_id, "India", "IN"),
        )
        db.execute(
            """INSERT INTO ont_relationships
               (id, from_id, from_type, to_id, to_type, rel_type, observed_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            ("r1", "n1", "NARRATIVE", loc_id, "LOCATION", "OBSERVED_IN", _now(), _now()),
        )
        db.commit()
        results = get_location_narratives(cur, "India")
        assert len(results) >= 1


# ── get_action_effectiveness ───────────────────────────────────────────────────

class TestGetActionEffectiveness:
    def test_empty_db(self, cur):
        from app.ontology.graph import get_action_effectiveness
        stats = get_action_effectiveness(cur, days=30)
        assert isinstance(stats, dict)
        assert stats.get("total", 0) == 0

    def test_counts_effective_actions(self, db, cur):
        from app.ontology.graph import get_action_effectiveness
        now = _now()
        db.execute(
            """INSERT INTO ont_actions
               (id, action_type, narrative_id, channel, outcome, nti_at_action, nti_72h_post, nti_delta, deployed_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("act1", "COUNTER", "narr1", "twitter", "EFFECTIVE", 70.0, 45.0, -25.0, now),
        )
        db.execute(
            """INSERT INTO ont_actions
               (id, action_type, narrative_id, channel, outcome, nti_at_action, nti_72h_post, nti_delta, deployed_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("act2", "COUNTER", "narr1", "reddit", "INEFFECTIVE", 60.0, 75.0, 15.0, now),
        )
        db.commit()
        stats = get_action_effectiveness(cur, days=30)
        assert stats.get("total", 0) == 2
        assert stats.get("effective", 0) == 1
        assert stats.get("ineffective", 0) == 1


# ── get_narrative_triggers ─────────────────────────────────────────────────────

class TestGetNarrativeTriggers:
    def test_empty_returns_empty_list(self, cur):
        from app.ontology.graph import get_narrative_triggers
        result = get_narrative_triggers(cur, "nonexistent")
        assert result == []

    def test_triggers_with_pre_positioning_flag(self, db, cur):
        from app.ontology.graph import get_narrative_triggers
        _seed_narrative(db, "n1")
        db.execute(
            "INSERT INTO ont_events (id, event_type, title, occurred_at, updated_at) VALUES (?,?,?,?,?)",
            ("ev1", "ELECTION", "General Election 2025", None, _now()),
        )
        db.execute(
            """INSERT INTO ont_relationships
               (id, from_id, from_type, to_id, to_type, rel_type, strength, observed_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("r1", "ev1", "EVENT", "n1", "NARRATIVE", "TRIGGERS", -12.0, _now(), _now()),
        )
        db.commit()
        triggers = get_narrative_triggers(cur, "n1")
        assert len(triggers) >= 1
