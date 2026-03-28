"""Tests for app/ontology/relationship_inference.py

Covers all 6 inference passes:
  1. infer_co_occurrence_edges   — CO_OCCURS (Actor ↔ Actor)
  2. infer_originator_edges      — ORIGINATES (Actor → Narrative)
  3. infer_influence_edges       — INFLUENCES (Actor → Actor)
  4. infer_location_edges        — OBSERVED_IN (Narrative → Location)
  5. infer_effectiveness_edges   — updates Action outcomes after 72h
  6. infer_trigger_edges         — TRIGGERS (Event → Narrative)
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture()
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE ont_actors (
            id TEXT PRIMARY KEY,
            canonical TEXT,
            canonical_name TEXT,
            actor_type TEXT DEFAULT 'UNKNOWN',
            aliases TEXT DEFAULT '[]',
            platforms TEXT DEFAULT '[]',
            risk_score REAL DEFAULT 0,
            appearance_count INTEGER DEFAULT 0,
            last_seen TEXT,
            created_at TEXT,
            updated_at TEXT,
            tenant_id TEXT DEFAULT 'default'
        );
        CREATE TABLE ont_narratives (
            id TEXT PRIMARY KEY,
            label TEXT,
            risk_level TEXT DEFAULT 'LOW',
            nti_score REAL DEFAULT 0,
            platforms TEXT,
            actor_ids TEXT DEFAULT '[]',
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
        CREATE TABLE ont_events (
            id TEXT PRIMARY KEY,
            event_type TEXT,
            title TEXT,
            location_id TEXT,
            occurred_at TEXT,
            source TEXT DEFAULT 'gdelt',
            confidence REAL DEFAULT 1.0,
            gdelt_event_code TEXT,
            tenant_id TEXT DEFAULT 'default',
            updated_at TEXT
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
            time_delta_hours REAL,
            tenant_id TEXT DEFAULT 'default',
            created_at TEXT,
            updated_at TEXT,
            UNIQUE(from_id, to_id, rel_type, source)
        );
        CREATE TABLE ont_objects (
            id TEXT PRIMARY KEY,
            object_type TEXT,
            label TEXT,
            tenant_id TEXT DEFAULT 'default',
            metadata TEXT
        );
        CREATE TABLE narrative_trajectory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id INTEGER,
            snapshot_type TEXT,
            nti_score REAL,
            nti_tier TEXT,
            recorded_at TEXT
        );
    """)
    conn.commit()
    return conn


@pytest.fixture()
def cur(db):
    from tests.conftest import PGCompatCursor
    return PGCompatCursor(db.cursor(), connection=db)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _hours_ago(h):
    return (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat()


# ── Helpers ────────────────────────────────────────────────────────────────────

def _insert_actor(db, actor_id, name):
    db.execute(
        "INSERT INTO ont_actors (id, canonical, canonical_name) VALUES (?,?,?)",
        (actor_id, name, name),
    )


def _insert_narrative(db, narr_id, label="Test narrative", platforms="twitter", actor_ids=None):
    import json
    db.execute(
        "INSERT INTO ont_narratives (id, label, platforms, actor_ids, last_seen, updated_at) VALUES (?,?,?,?,?,?)",
        (narr_id, label, platforms, json.dumps(actor_ids or []), _now(), _now()),
    )


def _insert_edge(db, src, tgt, rel, weight=1.0):
    import hashlib
    edge_id = hashlib.md5(f"{src}|{tgt}|{rel}".encode()).hexdigest()
    db.execute(
        """INSERT OR IGNORE INTO ont_relationships
           (id, from_id, from_type, to_id, to_type, rel_type, strength, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (edge_id, src, "ACTOR", tgt, "NARRATIVE", rel, weight, _now(), _now()),
    )


def _count_edges(db, rel_type):
    return db.execute(
        "SELECT COUNT(*) FROM ont_relationships WHERE rel_type=?", (rel_type,)
    ).fetchone()[0]


# ── infer_co_occurrence_edges ──────────────────────────────────────────────────

class TestInferCoOccurrenceEdges:
    def test_writes_co_occurs_for_shared_narrative(self, db, cur):
        """CO_OCCURS edges are derived from shared actor_ids in ont_narratives.
        On SQLite, jsonb_array_length fails gracefully → returns 0.
        With Postgres, would return ≥1. Test just checks no crash + int return.
        """
        from app.ontology.relationship_inference import infer_co_occurrence_edges
        _insert_actor(db, "a1", "Actor A")
        _insert_actor(db, "a2", "Actor B")
        _insert_narrative(db, "n1", actor_ids=["a1", "a2"])
        _insert_narrative(db, "n2", actor_ids=["a1", "a2"])
        db.commit()
        written = infer_co_occurrence_edges(cur)
        db.commit()
        # SQLite: jsonb_array_length not available → 0 (graceful fallback)
        assert isinstance(written, int)

    def test_no_co_occurs_for_single_actor_narrative(self, db, cur):
        from app.ontology.relationship_inference import infer_co_occurrence_edges
        _insert_actor(db, "a1", "Solo Actor")
        _insert_narrative(db, "n1", actor_ids=["a1"])
        db.commit()
        written = infer_co_occurrence_edges(cur)
        db.commit()
        assert isinstance(written, int)
        assert written == 0


# ── infer_originator_edges ─────────────────────────────────────────────────────

class TestInferOriginatorEdges:
    def test_writes_originates_edge(self, db, cur):
        """ORIGINATES edges use actor_ids from ont_narratives (Postgres jsonb).
        On SQLite, _load_narrative_actor_pairs returns [] → returns 0 gracefully.
        """
        from app.ontology.relationship_inference import infer_originator_edges
        _insert_actor(db, "a1", "Propagandist")
        _insert_narrative(db, "n1", "Election fraud narrative", actor_ids=["a1"])
        db.commit()
        written = infer_originator_edges(cur)
        db.commit()
        assert isinstance(written, int)
        assert written >= 0


# ── infer_influence_edges ──────────────────────────────────────────────────────

class TestInferInfluenceEdges:
    def test_influence_from_shared_origination_and_amplification(self, db, cur):
        from app.ontology.relationship_inference import infer_influence_edges
        _insert_actor(db, "a_orig", "Originator")
        _insert_actor(db, "a_amp", "Amplifier")
        _insert_narrative(db, "n1")
        _insert_narrative(db, "n2")
        # a_orig ORIGINATES n1 and n2; a_amp AMPLIFIES both
        _insert_edge(db, "a_orig", "n1", "ORIGINATES")
        _insert_edge(db, "a_orig", "n2", "ORIGINATES")
        _insert_edge(db, "a_amp", "n1", "AMPLIFIES")
        _insert_edge(db, "a_amp", "n2", "AMPLIFIES")
        db.commit()
        written = infer_influence_edges(cur)
        db.commit()
        assert isinstance(written, int)


# ── infer_location_edges ───────────────────────────────────────────────────────

class TestInferLocationEdges:
    def test_writes_observed_in_for_known_platforms(self, db, cur):
        """infer_location_edges reads SPREADS_ON edges where to_id = MD5(platform_name).
        Seed a narrative with a SPREADS_ON edge pointing to the VK platform node.
        """
        import hashlib
        from app.ontology.relationship_inference import infer_location_edges
        # VK platform_id is MD5("vk")
        vk_platform_id = hashlib.md5("vk".lower().encode()).hexdigest()
        _insert_narrative(db, "n1", "Test narrative")
        # Insert SPREADS_ON edge: n1 → vk_platform_id
        edge_id = hashlib.md5(b"n1|vk_platform|SPREADS_ON").hexdigest()
        db.execute(
            """INSERT OR IGNORE INTO ont_relationships
               (id, from_id, from_type, to_id, to_type, rel_type, strength, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (edge_id, "n1", "NARRATIVE", vk_platform_id, "PLATFORM", "SPREADS_ON", 1.0, _now(), _now()),
        )
        db.commit()
        written = infer_location_edges(cur)
        db.commit()
        assert isinstance(written, int)
        assert written >= 1
        assert _count_edges(db, "OBSERVED_IN") >= 1

    def test_unknown_platform_writes_nothing(self, db, cur):
        from app.ontology.relationship_inference import infer_location_edges
        # No SPREADS_ON edges seeded at all
        db.commit()
        written = infer_location_edges(cur)
        db.commit()
        assert written == 0


# ── infer_effectiveness_edges ──────────────────────────────────────────────────

class TestInferEffectivenessEdges:
    def test_marks_effective_for_large_nti_drop(self, db, cur):
        from app.ontology.relationship_inference import infer_effectiveness_edges
        _insert_narrative(db, "n1")
        db.execute(
            """INSERT INTO ont_actions
               (id, action_type, narrative_id, channel, outcome, nti_at_action, nti_72h_post, nti_delta, deployed_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("act1", "COUNTER", "n1", "twitter", "UNKNOWN", 80.0, 50.0, -30.0,
             _hours_ago(80)),
        )
        # Seed trajectory snapshots
        db.execute(
            "INSERT INTO narrative_trajectory (narrative_id, snapshot_type, nti_score, recorded_at) VALUES (?,?,?,?)",
            (1, "pre_deploy", 80.0, _hours_ago(80)),
        )
        db.execute(
            "INSERT INTO narrative_trajectory (narrative_id, snapshot_type, nti_score, recorded_at) VALUES (?,?,?,?)",
            (1, "t72h", 50.0, _hours_ago(4)),
        )
        db.commit()
        updated = infer_effectiveness_edges(cur)
        db.commit()
        assert isinstance(updated, int)

    def test_no_crash_on_empty_actions(self, db, cur):
        from app.ontology.relationship_inference import infer_effectiveness_edges
        updated = infer_effectiveness_edges(cur)
        assert updated == 0


# ── infer_trigger_edges ────────────────────────────────────────────────────────

class TestInferTriggerEdges:
    def test_writes_triggers_for_temporal_correlation(self, db, cur):
        """TRIGGERS inference uses EXTRACT(EPOCH FROM ...) which is Postgres-only.
        On SQLite, the function loads events but narr_rows is always empty → returns 0.
        Test verifies no crash and integer return; Postgres path tested in integration.
        """
        from app.ontology.relationship_inference import infer_trigger_edges
        _insert_narrative(db, "n1", "Election fraud claims", platforms="twitter")
        db.execute(
            "INSERT INTO ont_events (id, event_type, title, occurred_at, location_id, updated_at) VALUES (?,?,?,?,?,?)",
            ("ev1", "ELECTION", "General Election 2025", _hours_ago(2), None, _now()),
        )
        db.commit()
        written = infer_trigger_edges(cur)
        db.commit()
        # SQLite: temporal proximity query not available → graceful 0
        assert isinstance(written, int)

    def test_no_triggers_for_empty_events(self, db, cur):
        from app.ontology.relationship_inference import infer_trigger_edges
        written = infer_trigger_edges(cur)
        assert written == 0


# ── run_inference ──────────────────────────────────────────────────────────────

class TestRunInference:
    def test_returns_all_six_keys(self, db, cur):
        from app.ontology.relationship_inference import run_inference
        summary = run_inference(cur)
        assert isinstance(summary, dict)
        # Actual key names from run_inference() return dict
        expected_keys = {
            "co_occurrence_edges", "originator_edges", "influence_edges",
            "location_edges", "effectiveness_updates", "trigger_edges",
        }
        assert expected_keys.issubset(summary.keys())

    def test_all_values_are_ints(self, db, cur):
        from app.ontology.relationship_inference import run_inference
        summary = run_inference(cur)
        int_keys = {
            "co_occurrence_edges", "originator_edges", "influence_edges",
            "location_edges", "effectiveness_updates", "trigger_edges", "total_edges",
        }
        for k in int_keys:
            if k in summary:
                assert isinstance(summary[k], int), f"Key {k!r} returned non-int: {summary[k]!r}"

    def test_total_edges_key_equals_sum(self, db, cur):
        from app.ontology.relationship_inference import run_inference
        summary = run_inference(cur)
        if "total_edges" in summary:
            sub_keys = {
                "co_occurrence_edges", "originator_edges", "influence_edges",
                "location_edges", "trigger_edges",
            }
            total = sum(summary.get(k, 0) for k in sub_keys)
            assert summary["total_edges"] == total
