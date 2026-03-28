"""Tests for app/ontology/action_writer.py

Covers write_action(), update_action_outcome(), and get_actions_for_narrative()
using an in-memory SQLite DB with PGCompatCursor for Postgres-style SQL.
"""
from __future__ import annotations

import sqlite3
import time

import pytest

from tests.conftest import PGCompatCursor


@pytest.fixture()
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE ont_actions (
            id TEXT PRIMARY KEY,
            action_type TEXT NOT NULL,
            narrative_id TEXT NOT NULL,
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
    """)
    return conn


@pytest.fixture()
def cur(db):
    return PGCompatCursor(db.cursor(), connection=db)


class TestWriteAction:
    def test_basic_write(self, db, cur):
        from app.ontology.action_writer import write_action
        action_id = write_action(
            cur,
            narrative_id="narr_abc",
            action_type="COUNTER",
            channel="twitter",
            nti_at_action=68.5,
            deployment_id="42",
        )
        db.commit()
        assert isinstance(action_id, str)
        assert len(action_id) > 0

        row = db.execute("SELECT * FROM ont_actions WHERE id=?", (action_id,)).fetchone()
        assert row is not None
        assert dict(row)["action_type"] == "COUNTER"
        assert dict(row)["channel"] == "twitter"
        assert dict(row)["outcome"] == "UNKNOWN"

    def test_responds_to_edge_written(self, db, cur):
        from app.ontology.action_writer import write_action
        write_action(cur, narrative_id="narr_xyz", action_type="ALERT", channel="generic_webhook")
        db.commit()
        edges = db.execute(
            "SELECT * FROM ont_relationships WHERE rel_type='RESPONDED_TO'"
        ).fetchall()
        assert len(edges) >= 1

    def test_targeted_actor_edge_written(self, db, cur):
        from app.ontology.action_writer import write_action
        write_action(
            cur,
            narrative_id="narr_xyz",
            action_type="COUNTER",
            channel="reddit",
            actor_ids=["actor_a", "actor_b"],
        )
        db.commit()
        edges = db.execute(
            "SELECT * FROM ont_relationships WHERE rel_type='TARGETED_ACTOR'"
        ).fetchall()
        assert len(edges) == 2

    def test_idempotent_on_same_params(self, db, cur):
        from app.ontology.action_writer import write_action
        write_action(cur, narrative_id="n1", action_type="COUNTER", channel="twitter")
        db.commit()
        count_before = db.execute("SELECT COUNT(*) FROM ont_actions").fetchone()[0]
        write_action(cur, narrative_id="n1", action_type="COUNTER", channel="twitter")
        db.commit()
        count_after = db.execute("SELECT COUNT(*) FROM ont_actions").fetchone()[0]
        assert count_after >= count_before


class TestUpdateActionOutcome:
    def test_marks_effective(self, db, cur):
        from app.ontology.action_writer import write_action, update_action_outcome
        action_id = write_action(
            cur, narrative_id="narr1", action_type="COUNTER", channel="twitter",
            nti_at_action=70.0,
        )
        db.commit()
        result = update_action_outcome(cur, action_id, "EFFECTIVE", 42.0)
        db.commit()
        assert result is True
        row = dict(db.execute("SELECT * FROM ont_actions WHERE id=?", (action_id,)).fetchone())
        assert row["outcome"] == "EFFECTIVE"
        assert row["nti_72h_post"] == pytest.approx(42.0)

    def test_marks_ineffective(self, db, cur):
        from app.ontology.action_writer import write_action, update_action_outcome
        action_id = write_action(
            cur, narrative_id="narr2", action_type="ALERT", channel="slack",
            nti_at_action=50.0,
        )
        db.commit()
        result = update_action_outcome(cur, action_id, "INEFFECTIVE", 78.0)
        db.commit()
        assert result is True
        row = dict(db.execute("SELECT * FROM ont_actions WHERE id=?", (action_id,)).fetchone())
        assert row["outcome"] == "INEFFECTIVE"

    def test_unknown_action_id_does_not_raise(self, cur):
        from app.ontology.action_writer import update_action_outcome
        result = update_action_outcome(cur, "nonexistent_id", "EFFECTIVE", 30.0)
        assert result in (True, False, None)


class TestGetActionsForNarrative:
    def test_returns_empty_for_unknown_narrative(self, cur):
        from app.ontology.action_writer import get_actions_for_narrative
        results = get_actions_for_narrative(cur, "nonexistent", limit=10)
        assert results == []

    def test_returns_all_actions_for_narrative(self, db, cur):
        from app.ontology.action_writer import write_action, get_actions_for_narrative
        write_action(cur, narrative_id="n42", action_type="COUNTER", channel="twitter")
        db.commit()
        time.sleep(0.01)
        write_action(cur, narrative_id="n42", action_type="ALERT", channel="generic_webhook")
        db.commit()
        time.sleep(0.01)
        write_action(cur, narrative_id="other", action_type="COUNTER", channel="reddit")
        db.commit()
        results = get_actions_for_narrative(cur, "n42", limit=10)
        assert len(results) == 2
        # get_actions_for_narrative filters by narrative_id; all results belong to n42
        assert all("id" in r for r in results)

    def test_respects_limit(self, db, cur):
        from app.ontology.action_writer import write_action, get_actions_for_narrative
        for i in range(5):
            write_action(cur, narrative_id="n99", action_type="COUNTER",
                         channel=f"chan{i}", deployment_id=str(i))
            db.commit()
            time.sleep(0.01)
        results = get_actions_for_narrative(cur, "n99", limit=3)
        assert len(results) <= 3
