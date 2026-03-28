"""Integration tests — full pipeline end-to-end with a real SQLite database.

These tests spin up a temporary SQLite DB, seed it with realistic event data
across multiple topic clusters, run the complete narrative pipeline (LLM calls
mocked), and assert that the system produces correctly scored narratives, NTI
records, and counter-narrative responses.

Marker: pytest -m integration
"""

import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ── Helpers ───────────────────────────────────────────────────────────────────

UTC = timezone.utc

def _ts(offset_minutes: int = 0) -> str:
    return (datetime.now(UTC) - timedelta(minutes=offset_minutes)).isoformat()


def _event(
    platform: str,
    source: str,
    content: str,
    title: str = "",
    offset_minutes: int = 0,
) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "platform": platform,
        "source": source,
        "community": "news",
        "author": f"user_{source[:4]}",
        "title": title,
        "content": content,
        "url": f"https://example.com/{uuid.uuid4().hex[:8]}",
        "created_at": _ts(offset_minutes),
        "language": "en",
        "metadata": "{}",
    }


# Realistic seed events split across three distinct narrative clusters
SEED_EVENTS = [
    # Cluster A — economic narrative (10 events, 3 platforms)
    _event("rss",     "The Hindu",    "India GDP growth slows amid global headwinds, economists warn", offset_minutes=10),
    _event("rss",     "NDTV",         "Economic slowdown: RBI cuts growth forecast for FY26", offset_minutes=12),
    _event("reddit",  "r/india",      "India economy struggling with inflation and unemployment issues", offset_minutes=15),
    _event("reddit",  "r/worldnews",  "Indian rupee hits record low as trade deficit widens", offset_minutes=18),
    _event("twitter", "handle_a",     "India economic outlook downgraded by IMF for second quarter", offset_minutes=20),
    _event("twitter", "handle_b",     "Sensex drops 1200 points on India recession fears, FIIs sell", offset_minutes=22),
    _event("rss",     "LiveMint",     "Indian economy contracts in Q3, GDP at 5.1% vs 6.4% expected", offset_minutes=25),
    _event("reddit",  "r/economy",    "Why India GDP data cannot be trusted — methodology flaws", offset_minutes=28),
    _event("twitter", "handle_c",     "India economic crisis deepens as exports fall for third month", offset_minutes=30),
    _event("rss",     "ET",           "India's fiscal deficit widens to 6.4% of GDP amid slowdown", offset_minutes=32),

    # Cluster B — political narrative (10 events, 2 platforms)
    _event("rss",     "The Wire",     "Opposition demands PM Modi's resignation over corruption scandal", offset_minutes=5),
    _event("rss",     "Scroll",       "BJP leaders accused of electoral fraud in Uttar Pradesh elections", offset_minutes=8),
    _event("reddit",  "r/IndiaPolitics", "Modi government hiding poverty data: whistleblower claims", offset_minutes=11),
    _event("reddit",  "r/india",      "Crackdown on press freedom continues under BJP administration", offset_minutes=14),
    _event("rss",     "TheHindu",     "Supreme Court questions government over electoral bonds case", offset_minutes=16),
    _event("rss",     "NDTV",         "Rahul Gandhi accuses Modi of diverting funds to cronies in parliament", offset_minutes=19),
    _event("reddit",  "r/worldnews",  "India drops 10 places on World Press Freedom Index under Modi", offset_minutes=21),
    _event("rss",     "Scroll",       "CAA protests resume in major cities, hundreds detained", offset_minutes=23),
    _event("reddit",  "r/IndiaPolitics", "BJP wins UP by manipulating EVMs, claims opposition leader", offset_minutes=26),
    _event("rss",     "TheWire",      "Minorities fear BJP third term will accelerate democratic backslide", offset_minutes=29),

    # Cluster C — security/Kashmir narrative (8 events, 3 platforms)
    _event("twitter", "handle_d",     "Kashmir tensions rise as Pakistan army moves troops to LoC", offset_minutes=3),
    _event("twitter", "handle_e",     "India surgical strike fails — Pakistan claims destroyed 2 jets", offset_minutes=6),
    _event("rss",     "AlJazeera",    "Escalation at Line of Control: India-Pakistan skirmish reported", offset_minutes=9),
    _event("twitter", "handle_f",     "Kashmir lockdown reimposed as militants attack army convoy", offset_minutes=13),
    _event("twitter", "handle_g",     "Indian army commits human rights violations in Kashmir valley", offset_minutes=17),
    _event("rss",     "BBC",          "Kashmir: UN report documents civilian casualties in disputed region", offset_minutes=24),
    _event("twitter", "handle_h",     "Pakistan PM calls for UN intervention in Indian-occupied Kashmir", offset_minutes=27),
    _event("rss",     "Reuters",      "India-Pakistan border firing continues third day, 4 soldiers killed", offset_minutes=31),
]

MOCK_LLM_LABEL = json.dumps({
    "narrative_title": "Test Narrative",
    "risk_level": "MEDIUM",
    "recommended_action": "monitor",
    "sentiment": "negative",
    "risk_factors": ["economic_instability", "political_tension"],
    "coordinated": False,
    "political_actors": ["BJP", "Modi"],
})

MOCK_LLM_LABEL_HIGH = json.dumps({
    "narrative_title": "Coordinated Disinformation Campaign",
    "risk_level": "HIGH",
    "recommended_action": "counter",
    "sentiment": "hostile",
    "risk_factors": ["coordinated_amplification", "cross_platform_sync"],
    "coordinated": True,
    "political_actors": [],
})


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    """Set up a fully isolated SQLite database for each test."""
    db_path = tmp_path / "test_narratives.db"

    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "hash")
    monkeypatch.setenv("EMBEDDING_OFFLINE", "true")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test")

    # Clear all caches that may hold old DB paths
    from app.config import settings as settings_module
    settings_module.get_settings.cache_clear()

    from app.storage import database as db_module
    db_module.close_all_connections()

    try:
        from app.storage import db_provider
        db_provider._pool = None
    except Exception:
        pass

    from app.storage.database import init_db
    init_db()

    yield db_path

    # Cleanup
    settings_module.get_settings.cache_clear()
    db_module.close_all_connections()


@pytest.fixture()
def seeded_db(isolated_db):
    """Seed the isolated DB with SEED_EVENTS."""
    from app.storage.db_provider import connect, return_connection
    conn = connect()
    try:
        for evt in SEED_EVENTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO narrative_events
                    (event_id, platform, source, community, author,
                     title, content, url, created_at, language, metadata)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    evt["event_id"], evt["platform"], evt["source"],
                    evt["community"], evt["author"], evt["title"],
                    evt["content"], evt["url"], evt["created_at"],
                    evt["language"], evt["metadata"],
                ),
            )
        conn.commit()
    finally:
        return_connection(conn)
    return isolated_db


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestDatabaseInit:
    def test_init_db_creates_required_tables(self, isolated_db):
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        finally:
            return_connection(conn)

        required = {
            "narratives", "narrative_events", "narrative_memory",
            "nti_scores", "generated_narratives", "generated_responses",
        }
        missing = required - tables
        assert not missing, f"Missing tables after init_db: {missing}"

    def test_init_db_idempotent(self, isolated_db):
        """Running init_db twice should not raise."""
        from app.storage.database import init_db
        init_db()  # second call
        init_db()  # third call — must not error


class TestEventSeeding:
    def test_seed_events_inserted(self, seeded_db):
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM narrative_events").fetchone()[0]
        finally:
            return_connection(conn)
        assert count == len(SEED_EVENTS)

    def test_events_span_multiple_platforms(self, seeded_db):
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            platforms = {
                row[0]
                for row in conn.execute(
                    "SELECT DISTINCT platform FROM narrative_events"
                ).fetchall()
            }
        finally:
            return_connection(conn)
        assert len(platforms) >= 3, f"Expected 3+ platforms, got {platforms}"

    def test_events_span_multiple_sources(self, seeded_db):
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            count = conn.execute(
                "SELECT COUNT(DISTINCT source) FROM narrative_events"
            ).fetchone()[0]
        finally:
            return_connection(conn)
        assert count >= 5


class TestNarrativeClustering:
    def test_clustering_produces_clusters_from_seed_data(self, seeded_db):
        from app.storage.narrative_repository import get_activity_texts
        from app.intelligence.narrative_clustering import cluster_narratives

        texts = get_activity_texts(limit=100)
        assert len(texts) >= len(SEED_EVENTS) // 2, "Should load seeded events as texts"

        clusters = cluster_narratives(texts)
        assert isinstance(clusters, dict)
        assert len(clusters) >= 1, "Should produce at least 1 cluster"

        total_posts = sum(len(v) for v in clusters.values())
        assert total_posts > 0

    def test_clustering_handles_empty_input(self, isolated_db):
        from app.intelligence.narrative_clustering import cluster_narratives
        clusters = cluster_narratives([])
        assert clusters == {} or isinstance(clusters, dict)


class TestNTIScoring:
    def test_nti_score_range(self):
        from app.intelligence.nti import score_narrative
        result = score_narrative(
            narrative_id="test-001",
            cib_score=0.75,
            velocity_multiplier=3.0,
            source_tiers={"rt.com": "LOW", "sputnik.com": "LOW", "tass.ru": "LOW"},
            platform_count=4,
        )
        assert 0.0 <= result.nti <= 100.0
        assert result.tier in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
        assert 0.0 <= result.confidence <= 1.0

    def test_nti_high_cib_escalates_tier(self):
        from app.intelligence.nti import score_narrative
        result = score_narrative(
            narrative_id="test-002",
            cib_score=0.9,
            velocity_multiplier=4.0,
            source_tiers={"low_src": "LOW", "low_src2": "LOW"},
            platform_count=5,
        )
        assert result.tier in ("HIGH", "CRITICAL"), (
            f"Expected HIGH/CRITICAL with max CIB+velocity, got {result.tier} (NTI={result.nti})"
        )

    def test_nti_low_signals_stays_low(self):
        from app.intelligence.nti import score_narrative
        result = score_narrative(
            narrative_id="test-003",
            cib_score=0.0,
            velocity_multiplier=0.8,
            source_tiers={"bbc.com": "HIGH", "reuters.com": "HIGH"},
            platform_count=1,
        )
        assert result.tier in ("LOW", "MEDIUM"), (
            f"Expected LOW/MEDIUM with minimal signals, got {result.tier} (NTI={result.nti})"
        )

    def test_nti_missing_signals_reduces_confidence(self):
        from app.intelligence.nti import score_narrative
        # Full signals
        full = score_narrative(
            narrative_id="test-004",
            cib_score=0.5,
            velocity_multiplier=2.0,
            source_tiers={"src": "MEDIUM"},
            platform_count=3,
        )
        # Missing signals
        sparse = score_narrative(narrative_id="test-005")
        assert full.confidence >= sparse.confidence

    def test_nti_drivers_sum_to_score(self):
        from app.intelligence.nti import score_narrative
        result = score_narrative(
            narrative_id="test-006",
            cib_score=0.5,
            velocity_multiplier=2.0,
            source_tiers={"src": "LOW"},
            platform_count=3,
        )
        driver_sum = sum(d.contribution for d in result.drivers)
        assert abs(driver_sum - result.nti) < 0.1, (
            f"Driver contributions {driver_sum:.2f} should match NTI {result.nti:.2f}"
        )

    def test_nti_persist_and_retrieve(self, isolated_db):
        from app.intelligence.nti import persist_nti_score, get_nti_score, score_narrative
        result = score_narrative(
            narrative_id="persist-test",
            cib_score=0.6,
            velocity_multiplier=2.5,
            platform_count=3,
        )
        persist_nti_score("persist-test", result)
        retrieved = get_nti_score("persist-test")
        assert retrieved is not None
        assert abs(retrieved["nti_score"] - result.nti) < 0.01
        assert retrieved["tier"] == result.tier


class TestNTITemporalDecay:
    """Validate that the recency_decay signal correctly degrades stale narratives."""

    def test_fresh_narrative_no_decay(self):
        from app.intelligence.nti_transforms import recency_decay_transform
        sig = recency_decay_transform(hours_since_last_activity=1.0)
        assert sig.normalized >= 0.95, "Fresh narrative should have minimal decay"

    def test_48h_old_narrative_decays(self):
        from app.intelligence.nti_transforms import recency_decay_transform
        # At 48h (top of cooling boundary) decay = 0.90; by 60h it drops further
        sig_48 = recency_decay_transform(hours_since_last_activity=48.0)
        sig_60 = recency_decay_transform(hours_since_last_activity=60.0)
        assert sig_48.normalized < 1.0, "48h-old narrative should have some decay vs fresh"
        assert sig_60.normalized < 0.80, "60h-old narrative should have noticeable decay"

    def test_week_old_narrative_heavy_decay(self):
        from app.intelligence.nti_transforms import recency_decay_transform
        sig = recency_decay_transform(hours_since_last_activity=168.0)
        assert sig.normalized < 0.5, "Week-old narrative should have heavy decay"

    def test_none_hours_returns_present_false(self):
        from app.intelligence.nti_transforms import recency_decay_transform
        sig = recency_decay_transform(hours_since_last_activity=None)
        assert not sig.present

    def test_decay_is_applied_in_nti_score(self):
        from app.intelligence.nti import score_narrative
        fresh = score_narrative(
            narrative_id="fresh",
            cib_score=0.5,
            velocity_multiplier=2.0,
            platform_count=3,
            hours_since_last_activity=1.0,
        )
        stale = score_narrative(
            narrative_id="stale",
            cib_score=0.5,
            velocity_multiplier=2.0,
            platform_count=3,
            hours_since_last_activity=168.0,
        )
        assert fresh.nti > stale.nti, (
            f"Fresh narrative NTI ({fresh.nti}) should exceed stale ({stale.nti})"
        )


class TestNarrativePipelineIntegration:
    """End-to-end pipeline run with mocked LLM and real DB."""

    @patch("app.pipeline.narrative_pipeline.label_cluster", return_value=MOCK_LLM_LABEL)
    @patch("app.pipeline.narrative_pipeline.generate_response", return_value="Counter: India's economy is growing at 7%+ in real terms.")
    def test_pipeline_creates_narrative_records(self, mock_resp, mock_label, seeded_db):
        from app.pipeline.narrative_pipeline import run_narrative_pipeline
        from app.storage.db_provider import connect, return_connection

        run_narrative_pipeline()

        conn = connect()
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM generated_narratives"
            ).fetchone()[0]
        finally:
            return_connection(conn)

        assert count >= 1, "Pipeline should produce at least 1 narrative record"

    @patch("app.pipeline.narrative_pipeline.label_cluster", return_value=MOCK_LLM_LABEL)
    @patch("app.pipeline.narrative_pipeline.generate_response", return_value="Counter narrative response text")
    def test_pipeline_creates_response_records(self, mock_resp, mock_label, seeded_db):
        from app.pipeline.narrative_pipeline import run_narrative_pipeline
        from app.storage.db_provider import connect, return_connection

        run_narrative_pipeline()

        conn = connect()
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM generated_responses"
            ).fetchone()[0]
        finally:
            return_connection(conn)

        assert count >= 1, "Pipeline should generate at least 1 response record"

    @patch("app.pipeline.narrative_pipeline.label_cluster", return_value=MOCK_LLM_LABEL)
    @patch("app.pipeline.narrative_pipeline.generate_response", return_value="Counter narrative")
    def test_pipeline_persists_nti_scores(self, mock_resp, mock_label, seeded_db):
        from app.pipeline.narrative_pipeline import run_narrative_pipeline
        from app.storage.db_provider import connect, return_connection

        run_narrative_pipeline()

        conn = connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM nti_scores").fetchone()[0]
        finally:
            return_connection(conn)

        assert count >= 1, "Pipeline should persist NTI scores"

    @patch("app.pipeline.narrative_pipeline.label_cluster", return_value=MOCK_LLM_LABEL)
    @patch("app.pipeline.narrative_pipeline.generate_response", return_value="Counter")
    def test_pipeline_handles_empty_db_gracefully(self, mock_resp, mock_label, isolated_db):
        """Pipeline on empty DB should not raise — it should complete with 0 narratives."""
        from app.pipeline.narrative_pipeline import run_narrative_pipeline
        run_narrative_pipeline()  # must not raise

    @patch("app.pipeline.narrative_pipeline.label_cluster", return_value=MOCK_LLM_LABEL_HIGH)
    @patch("app.pipeline.narrative_pipeline.generate_response", return_value="Urgent counter-narrative")
    def test_pipeline_escalates_high_risk(self, mock_resp, mock_label, seeded_db):
        from app.pipeline.narrative_pipeline import run_narrative_pipeline
        from app.storage.db_provider import connect, return_connection

        run_narrative_pipeline()

        conn = connect()
        try:
            high_count = conn.execute(
                "SELECT COUNT(*) FROM generated_narratives WHERE risk_level IN ('HIGH','CRITICAL')"
            ).fetchone()[0]
        finally:
            return_connection(conn)

        assert high_count >= 1, "HIGH-risk label should produce HIGH/CRITICAL narrative record"

    @patch("app.pipeline.narrative_pipeline.label_cluster", side_effect=Exception("LLM timeout"))
    @patch("app.pipeline.narrative_pipeline.generate_response", return_value="fallback")
    def test_pipeline_recovers_from_llm_failure(self, mock_resp, mock_label, seeded_db):
        """If LLM fails, pipeline should not crash — it should continue other clusters."""
        from app.pipeline.narrative_pipeline import run_narrative_pipeline
        # Should not raise even with LLM failure
        run_narrative_pipeline()


class TestIngestionPipeline:
    def test_run_collector_records_success(self, isolated_db):
        from app.pipeline.ingestion_pipeline import run_collector
        executed = []
        result = run_collector("test_source", lambda: executed.append(True))
        assert result["status"] == "success"
        assert result["name"] == "test_source"
        assert executed == [True]

    def test_run_collector_records_failure(self, isolated_db):
        def bad_collector():
            raise RuntimeError("Network timeout")

        from app.pipeline.ingestion_pipeline import run_collector
        result = run_collector("bad_source", bad_collector)
        assert result["status"] == "failed"
        assert "Network timeout" in result["error"]

    def test_ingestion_skips_unimplemented_collectors(self, isolated_db, monkeypatch):
        from app.pipeline import ingestion_pipeline

        monkeypatch.setattr(ingestion_pipeline, "get_sources", lambda: [{"name": "unknown_xyz"}])
        monkeypatch.setattr(ingestion_pipeline, "load_collector", lambda n: None)

        class S:
            collector_max_workers = 1

        monkeypatch.setattr(ingestion_pipeline, "get_settings", lambda: S())

        result = ingestion_pipeline.run_ingestion()
        assert result["scheduled_sources"] == 0


class TestCIBDetector:
    def test_cib_detects_coordinated_cluster(self):
        from app.intelligence.cib_detector import score_events_for_cib

        # Same content from 3 different platforms within tight window
        now = datetime.now(UTC)
        events = [
            {
                "event_id": f"e{i}",
                "platform": plat,
                "source": f"src_{i}",
                "title": "India economy collapsing under Modi government",
                "content": "India's GDP has fallen drastically and the Modi government is hiding the truth about the economic collapse.",
                "created_at": (now - timedelta(minutes=i)).isoformat(),
            }
            for i, plat in enumerate(["twitter", "reddit", "twitter", "reddit"])
        ]
        scores = score_events_for_cib(events)
        assert isinstance(scores, list)
        # With nearly identical content across platforms, should detect coordination
        if scores:
            top_score = max(s[1] for s in scores)
            assert top_score > 0.0

    def test_cib_returns_empty_for_diverse_content(self):
        from app.intelligence.cib_detector import score_events_for_cib

        now = datetime.now(UTC)
        events = [
            {
                "event_id": f"e{i}",
                "platform": "rss",
                "source": f"newspaper_{i}",
                "title": f"Unique story {i}: {topic}",
                "content": f"This is a completely different story about {topic} with unique information that does not overlap.",
                "created_at": (now - timedelta(hours=i * 2)).isoformat(),
            }
            for i, topic in enumerate(["sports", "science", "cooking", "travel", "finance"])
        ]
        scores = score_events_for_cib(events)
        if scores:
            top_score = max(s[1] for s in scores)
            assert top_score < 0.5, "Diverse organic content should not trigger CIB"


class TestAlertingIntegration:
    def test_critical_narrative_triggers_alert_check(self, isolated_db):
        """Verify alerting module can process a CRITICAL narrative without error."""
        from app.intelligence.nti import score_narrative
        from app.services.alerting import check_and_fire_alerts

        result = score_narrative(
            narrative_id="alert-test",
            cib_score=0.95,
            velocity_multiplier=4.5,
            source_tiers={"src1": "LOW", "src2": "LOW", "src3": "LOW"},
            platform_count=5,
        )
        assert result.tier in ("HIGH", "CRITICAL")

        # Should not raise even if webhook URL is not configured
        try:
            check_and_fire_alerts()
        except Exception as exc:
            pytest.fail(f"check_and_fire_alerts raised unexpectedly: {exc}")


class TestDataContracts:
    """Validate that key data structures are self-consistent."""

    def test_nti_result_serializes_to_dict(self):
        from app.intelligence.nti import score_narrative
        result = score_narrative(
            narrative_id="serial-test",
            cib_score=0.5,
            velocity_multiplier=2.0,
        )
        d = result.to_dict()
        assert isinstance(d["nti"], float)
        assert isinstance(d["tier"], str)
        assert isinstance(d["drivers"], list)
        assert isinstance(d["missing_signals"], list)
        assert isinstance(d["computed_at"], str)

    def test_nti_transforms_return_nti_signal(self):
        from app.intelligence.nti_transforms import (
            cib_transform, velocity_transform,
            source_unreliability_transform, platform_spread_transform,
            persistence_transform, recency_decay_transform,
        )
        from app.intelligence.nti_transforms import NTISignal

        signals = [
            cib_transform(0.5),
            cib_transform(None),
            velocity_transform(2.0),
            velocity_transform(None),
            source_unreliability_transform({"src": "LOW"}),
            source_unreliability_transform(None),
            platform_spread_transform(3),
            platform_spread_transform(None),
            persistence_transform(
                datetime.now(UTC) - timedelta(days=5),
                datetime.now(UTC),
                100,
            ),
            persistence_transform(None, None, None),
            recency_decay_transform(12.0),
            recency_decay_transform(None),
        ]
        for sig in signals:
            assert isinstance(sig, NTISignal)
            assert 0.0 <= sig.normalized <= 1.0
            assert 0.0 <= sig.confidence <= 1.0
            assert isinstance(sig.present, bool)
