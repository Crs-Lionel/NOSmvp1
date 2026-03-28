"""Tests for the Narrative Threat Index (NTI) system.

Covers:
  - Individual signal transforms (nti_transforms.py)
  - Composite scoring engine (nti.py)
  - Tier classification at boundaries
  - Confidence intervals and missing-signal penalty
  - Calibration feedback and weight suggestions (nti_calibration.py)
  - Score persistence and retrieval (DB-backed)
"""

from __future__ import annotations

import csv
import importlib
import json
import runpy
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.intelligence.nti_transforms import (
    actor_risk_transform,
    cib_transform,
    persistence_transform,
    platform_spread_transform,
    source_unreliability_transform,
    velocity_transform,
)
from app.intelligence.nti import NTIResult, score_narrative, _tier_for


# ── Transform tests ───────────────────────────────────────────────────────────

class TestCIBTransform:
    def test_high_cib(self):
        sig = cib_transform(0.75)
        assert sig.present is True
        assert sig.normalized == pytest.approx(0.75)
        assert sig.confidence > 0.9
        assert "HIGH" in sig.description

    def test_moderate_cib(self):
        sig = cib_transform(0.45)
        assert sig.normalized == pytest.approx(0.45)
        assert "MODERATE" in sig.description

    def test_low_cib(self):
        sig = cib_transform(0.1)
        assert sig.normalized == pytest.approx(0.1)
        assert "low" in sig.description.lower()

    def test_clamps_above_one(self):
        sig = cib_transform(1.5)
        assert sig.normalized == pytest.approx(1.0)

    def test_clamps_below_zero(self):
        sig = cib_transform(-0.2)
        assert sig.normalized == pytest.approx(0.0)

    def test_missing(self):
        sig = cib_transform(None)
        assert sig.present is False
        assert sig.normalized == pytest.approx(0.0)
        assert sig.confidence == pytest.approx(0.0)


class TestVelocityTransform:
    def test_spike(self):
        sig = velocity_transform(4.0)
        assert sig.normalized == pytest.approx(4.0 / 5.0)
        assert "rapid" in sig.description.lower()

    def test_baseline(self):
        sig = velocity_transform(1.0)
        assert sig.normalized == pytest.approx(0.2)

    def test_max_clamp(self):
        sig = velocity_transform(10.0)
        assert sig.normalized == pytest.approx(1.0)

    def test_zero(self):
        sig = velocity_transform(0.0)
        assert sig.normalized == pytest.approx(0.0)

    def test_missing(self):
        sig = velocity_transform(None)
        assert sig.present is False


class TestSourceUnreliabilityTransform:
    def test_all_low(self):
        sig = source_unreliability_transform({"src_a": "LOW", "src_b": "LOW"})
        assert sig.normalized == pytest.approx(0.9)

    def test_all_high(self):
        sig = source_unreliability_transform({"src_a": "HIGH", "src_b": "HIGH"})
        assert sig.normalized == pytest.approx(0.0)

    def test_mixed(self):
        sig = source_unreliability_transform({"src_a": "HIGH", "src_b": "LOW"})
        # (0.0 + 0.9) / 2 = 0.45
        assert sig.normalized == pytest.approx(0.45)

    def test_empty_uses_default(self):
        sig = source_unreliability_transform({})
        assert sig.present is False
        assert 0.0 <= sig.normalized <= 1.0

    def test_none_uses_default(self):
        sig = source_unreliability_transform(None)
        assert sig.present is False
        assert sig.confidence < 0.5


class TestActorRiskTransform:
    """Behavioral actor risk — derived from internal actor registry signals only."""

    def _actor(self, name: str, risk_score: float, cib_count: int = 0,
               appearance_count: int = 5, platform_count: int = 1) -> dict:
        return {
            "canonical_name": name,
            "risk_score": risk_score,
            "cib_count": cib_count,
            "appearance_count": appearance_count,
            "platforms": ["p"] * platform_count,
        }

    def test_high_risk_actor(self):
        actors = [self._actor("Actor X", risk_score=0.9, cib_count=3, appearance_count=5, platform_count=4)]
        sig = actor_risk_transform(actors)
        assert sig.present is True
        assert sig.normalized > 0.5
        assert "Actor X" in sig.description

    def test_multiple_actors_picks_max(self):
        actors = [
            self._actor("Low Risk", risk_score=0.1, cib_count=0, platform_count=1),
            self._actor("High Risk", risk_score=0.9, cib_count=4, appearance_count=5, platform_count=5),
        ]
        sig = actor_risk_transform(actors)
        assert "High Risk" in sig.description
        assert sig.normalized > 0.5

    def test_cib_ratio_contributes(self):
        # CIB-heavy actor should score higher than clean actor with same risk_score
        clean  = actor_risk_transform([self._actor("Clean", risk_score=0.5, cib_count=0)])
        flagged = actor_risk_transform([self._actor("Flagged", risk_score=0.5, cib_count=5, appearance_count=5)])
        assert flagged.normalized > clean.normalized

    def test_no_actors(self):
        sig = actor_risk_transform(None)
        assert sig.present is False
        assert sig.normalized == pytest.approx(0.0)

    def test_empty_list(self):
        sig = actor_risk_transform([])
        assert sig.present is False


class TestPlatformSpreadTransform:
    def test_wide(self):
        sig = platform_spread_transform(6)
        assert sig.normalized == pytest.approx(1.0)
        assert "wide" in sig.description.lower()

    def test_single(self):
        sig = platform_spread_transform(1)
        assert sig.normalized == pytest.approx(1 / 6, abs=1e-4)
        assert "single" in sig.description.lower()

    def test_missing(self):
        sig = platform_spread_transform(None)
        assert sig.present is False


class TestPersistenceTransform:
    def _dt(self, days_ago: int) -> datetime:
        return datetime.now(tz=timezone.utc) - timedelta(days=days_ago)

    def test_entrenched(self):
        sig = persistence_transform(self._dt(45), self._dt(0), 1000)
        assert sig.normalized == pytest.approx(1.0)
        assert "entrenched" in sig.description.lower()

    def test_emerging(self):
        sig = persistence_transform(self._dt(1), self._dt(0), 5)
        assert sig.normalized < 0.2
        assert "emerging" in sig.description.lower()

    def test_missing(self):
        sig = persistence_transform(None, None, None)
        assert sig.present is False


# ── Composite scoring tests ───────────────────────────────────────────────────

class TestNTIScoring:
    def _base_kwargs(self, **overrides):
        kwargs = dict(
            narrative_id="test-001",
            cib_score=0.0,
            velocity_multiplier=1.0,
            source_tiers={"src": "HIGH"},
            actor_registry_scores=None,
            platform_count=1,
        )
        kwargs.update(overrides)
        return kwargs

    def test_low_threat(self):
        result = score_narrative(**self._base_kwargs())
        assert isinstance(result, NTIResult)
        assert result.tier == "LOW"
        assert result.nti < 30

    def test_high_cib_lifts_score(self):
        result = score_narrative(**self._base_kwargs(cib_score=0.9, velocity_multiplier=3.0))
        assert result.nti > 30
        assert result.tier in ("MEDIUM", "HIGH", "CRITICAL")

    def test_full_threat(self):
        result = score_narrative(
            narrative_id="test-max",
            cib_score=1.0,
            velocity_multiplier=5.0,
            source_tiers={"src": "LOW"},
            actor_registry_scores=[{
                "canonical_name": "X",
                "risk_score": 1.0,
                "cib_count": 10,
                "appearance_count": 10,
                "platforms": ["twitter", "reddit", "twitter", "reddit", "twitter"],
            }],
            platform_count=6,
        )
        assert result.nti >= 75
        assert result.tier == "CRITICAL"

    def test_zero_threat_all_missing(self):
        result = score_narrative(narrative_id="test-empty")
        assert result.nti == pytest.approx(0.0)
        assert result.tier == "LOW"
        assert len(result.missing_signals) > 0

    def test_confidence_decreases_with_missing_signals(self):
        full   = score_narrative(**self._base_kwargs(cib_score=0.5, velocity_multiplier=2.0, platform_count=3))
        sparse = score_narrative(narrative_id="sparse")
        assert full.confidence > sparse.confidence

    def test_drivers_sorted_by_contribution(self):
        result = score_narrative(**self._base_kwargs(cib_score=0.8, velocity_multiplier=2.0))
        contribs = [d.contribution for d in result.drivers]
        assert contribs == sorted(contribs, reverse=True)

    def test_drivers_list_not_empty(self):
        result = score_narrative(**self._base_kwargs(cib_score=0.5))
        assert len(result.drivers) > 0

    def test_to_dict_serializable(self):
        result = score_narrative(**self._base_kwargs(cib_score=0.5))
        d = result.to_dict()
        assert "nti" in d
        assert "tier" in d
        assert "drivers" in d
        json.dumps(d)  # must be JSON-serializable

    def test_custom_weights(self):
        # Give all weight to CIB, zero everything else
        weights = {"cib": 1.0, "velocity": 0.0, "source_unreliability": 0.0, "actor_risk": 0.0, "platform_spread": 0.0}
        result = score_narrative(
            narrative_id="custom",
            cib_score=0.5,
            velocity_multiplier=5.0,   # would normally score high
            weights=weights,
            weight_set_name="test_custom",
        )
        # With velocity weight=0, only CIB contributes
        assert result.nti == pytest.approx(50.0, abs=5.0)

    def test_weight_set_name_recorded(self):
        result = score_narrative(
            narrative_id="wname",
            cib_score=0.3,
            weight_set_name="my_custom_v3",
        )
        assert result.weight_set_name == "my_custom_v3"

    def test_persistence_bonus_additive(self):
        now = datetime.now(tz=timezone.utc)
        with_persistence = score_narrative(
            narrative_id="with_p",
            cib_score=0.3,
            first_seen=now - timedelta(days=30),
            last_seen=now,
            total_posts=500,
        )
        without_persistence = score_narrative(
            narrative_id="without_p",
            cib_score=0.3,
        )
        assert with_persistence.nti > without_persistence.nti


# ── Tier threshold tests ──────────────────────────────────────────────────────

class TestTierBoundaries:
    @pytest.mark.parametrize("score,expected", [
        (0.0,   "LOW"),
        (29.9,  "LOW"),
        (30.0,  "MEDIUM"),
        (54.9,  "MEDIUM"),
        (55.0,  "HIGH"),
        (74.9,  "HIGH"),
        (75.0,  "CRITICAL"),
        (100.0, "CRITICAL"),
    ])
    def test_tier_for(self, score, expected):
        assert _tier_for(score) == expected


# ── Calibration tests ─────────────────────────────────────────────────────────

class TestNTICalibration:
    def test_get_active_weights_returns_defaults_on_empty_db(self):
        from app.services.nti_calibration import get_active_weights, DEFAULT_WEIGHTS
        # connect is a local import inside get_active_weights — patch at source
        with patch("app.storage.db_provider.connect", side_effect=Exception("no db")):
            weights, name = get_active_weights()
        assert weights == DEFAULT_WEIGHTS
        assert name == "default_v1"

    def test_suggest_weights_not_enough_data(self):
        from app.services.nti_calibration import suggest_weight_adjustments
        with patch("app.services.nti_calibration.get_feedback_summary", return_value={"total": 3}):
            result = suggest_weight_adjustments()
        assert result["suggested_weights"] is None
        assert "10" in result["suggestion"]

    def test_suggest_weights_high_upgrade_rate(self):
        from app.services.nti_calibration import suggest_weight_adjustments, DEFAULT_WEIGHTS
        with patch("app.services.nti_calibration.get_feedback_summary", return_value={
            "total": 20, "upgrade_rate": 0.55, "downgrade_rate": 0.10
        }):
            with patch("app.services.nti_calibration.get_active_weights", return_value=(dict(DEFAULT_WEIGHTS), "default_v1")):
                result = suggest_weight_adjustments()
        assert result["suggested_weights"] is not None
        # CIB should have been bumped up
        assert result["suggested_weights"]["cib"] > DEFAULT_WEIGHTS["cib"]

    def test_suggest_weights_high_downgrade_rate(self):
        from app.services.nti_calibration import suggest_weight_adjustments, DEFAULT_WEIGHTS
        with patch("app.services.nti_calibration.get_feedback_summary", return_value={
            "total": 15, "upgrade_rate": 0.05, "downgrade_rate": 0.55
        }):
            with patch("app.services.nti_calibration.get_active_weights", return_value=(dict(DEFAULT_WEIGHTS), "default_v1")):
                result = suggest_weight_adjustments()
        assert result["suggested_weights"] is not None
        # source_unreliability should have been reduced
        assert result["suggested_weights"]["source_unreliability"] < DEFAULT_WEIGHTS["source_unreliability"]

    def test_suggested_weights_sum_to_one(self):
        from app.services.nti_calibration import suggest_weight_adjustments, DEFAULT_WEIGHTS
        with patch("app.services.nti_calibration.get_feedback_summary", return_value={
            "total": 20, "upgrade_rate": 0.5, "downgrade_rate": 0.1
        }):
            with patch("app.services.nti_calibration.get_active_weights", return_value=(dict(DEFAULT_WEIGHTS), "default_v1")):
                result = suggest_weight_adjustments()
        suggested = result["suggested_weights"]
        if suggested:
            total = sum(suggested.values())
            assert abs(total - 1.0) < 0.01


# ── Persist / retrieve tests ──────────────────────────────────────────────────

class TestNTIPersistence:
    def test_persist_and_retrieve(self, tmp_path, monkeypatch):
        """Integration test: write NTI score to SQLite, read it back."""
        import importlib

        from app.config import settings as settings_module
        import app.storage.database as database_module
        from app.intelligence.nti import persist_nti_score, get_nti_score

        db_path = tmp_path / "test.db"
        monkeypatch.setenv("APP_ENV", "local")
        monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
        monkeypatch.setenv("DATABASE_PATH", str(db_path))
        monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
        monkeypatch.setenv("MULTI_TENANT", "true")

        settings_module.get_settings.cache_clear()
        settings_module = importlib.reload(settings_module)
        database_module = importlib.reload(database_module)
        database_module.init_db()

        result = score_narrative(
            narrative_id="persist-test",
            cib_score=0.6,
            velocity_multiplier=2.5,
        )
        persist_nti_score("persist-test", result)

        row = get_nti_score("persist-test")
        assert row is not None
        assert abs(row["nti_score"] - result.nti) < 0.01
        assert row["tier"] == result.tier
        assert isinstance(row["drivers"], list)


class TestNTICsvCalibration:
    def _bootstrap_env(self, tmp_path, monkeypatch):
        from app.config import settings as settings_module
        import app.storage.database as database_module

        db_path = tmp_path / "calibration.db"
        monkeypatch.setenv("APP_ENV", "local")
        monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
        monkeypatch.setenv("DATABASE_PATH", str(db_path))
        monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
        monkeypatch.setenv("MULTI_TENANT", "true")

        settings_module.get_settings.cache_clear()
        settings_module = importlib.reload(settings_module)
        database_module = importlib.reload(database_module)
        database_module.init_db()
        return db_path

    def _seed_nti_event_pair(self, narrative_id: str, event_id: str, nti_score: float, tier: str) -> None:
        from app.services.tenant_context import get_tenant_id
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute

        conn = connect()
        try:
            tenant_id = get_tenant_id()
            execute(
                conn,
                """
                INSERT INTO narrative_events
                    (event_id, legacy_narrative_id, platform, source, content, created_at, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    int(narrative_id),
                    "rss",
                    "test-source",
                    f"content for {event_id}",
                    datetime.now(timezone.utc).isoformat(),
                    tenant_id,
                ),
            )
            execute(
                conn,
                """
                INSERT INTO nti_scores
                    (narrative_id, nti_score, confidence, tier,
                     drivers, missing_signals, weight_set_name, computed_at, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    narrative_id,
                    nti_score,
                    0.9,
                    tier,
                    "[]",
                    "[]",
                    "default_v1",
                    datetime.now(timezone.utc).isoformat(),
                    tenant_id,
                ),
            )
            conn.commit()
        finally:
            return_connection(conn)

    def _write_labels_csv(self, path, rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "row_num",
                    "event_id",
                    "label_risk_score",
                    "label_narrative_type",
                    "label_sentiment",
                    "label_notes",
                ],
            )
            writer.writeheader()
            for index, row in enumerate(rows, start=1):
                payload = {"row_num": index, **row}
                writer.writerow(payload)

    def test_import_csv_labels_valid_and_duplicate_safe(self, tmp_path, monkeypatch):
        self._bootstrap_env(tmp_path, monkeypatch)
        from app.services.nti_calibration import import_csv_calibration_labels
        from app.storage.db_provider import connect, return_connection

        self._seed_nti_event_pair("1", "evt-1", 12.0, "LOW")
        self._seed_nti_event_pair("2", "evt-2", 80.0, "CRITICAL")
        csv_path = tmp_path / "labels.csv"
        self._write_labels_csv(
            csv_path,
            [
                {
                    "event_id": "evt-1",
                    "label_risk_score": "low",
                    "label_narrative_type": "neutral",
                    "label_sentiment": "neutral",
                    "label_notes": "benign",
                },
                {
                    "event_id": "evt-2",
                    "label_risk_score": "critical",
                    "label_narrative_type": "propaganda",
                    "label_sentiment": "negative",
                    "label_notes": "serious escalation",
                },
            ],
        )

        report = import_csv_calibration_labels(csv_path)
        assert report["total_labeled_rows"] == 2
        assert report["matched_rows"] == 2
        assert report["imported_rows"] == 2
        assert report["duplicate_rows"] == 0
        assert report["unmatched_rows"] == 0
        assert report["spearman_correlation"] == pytest.approx(1.0)

        second = import_csv_calibration_labels(csv_path)
        assert second["imported_rows"] == 0
        assert second["duplicate_rows"] == 2

        conn = connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM nti_analyst_feedback").fetchone()[0]
            assert count == 2
        finally:
            return_connection(conn)

    def test_import_csv_labels_rejects_invalid_risk_score(self, tmp_path, monkeypatch):
        self._bootstrap_env(tmp_path, monkeypatch)
        from app.services.nti_calibration import import_csv_calibration_labels

        csv_path = tmp_path / "invalid.csv"
        self._write_labels_csv(
            csv_path,
            [
                {
                    "event_id": "evt-1",
                    "label_risk_score": "urgent",
                    "label_narrative_type": "neutral",
                    "label_sentiment": "neutral",
                    "label_notes": "bad label",
                }
            ],
        )

        with pytest.raises(ValueError, match="label_risk_score"):
            import_csv_calibration_labels(csv_path)

    def test_import_csv_labels_reports_unmatched_rows(self, tmp_path, monkeypatch):
        self._bootstrap_env(tmp_path, monkeypatch)
        from app.services.nti_calibration import import_csv_calibration_labels

        self._seed_nti_event_pair("1", "evt-1", 20.0, "LOW")
        csv_path = tmp_path / "mixed.csv"
        self._write_labels_csv(
            csv_path,
            [
                {
                    "event_id": "evt-1",
                    "label_risk_score": "medium",
                    "label_narrative_type": "discussion",
                    "label_sentiment": "neutral",
                    "label_notes": "matched",
                },
                {
                    "event_id": "evt-missing",
                    "label_risk_score": "high",
                    "label_narrative_type": "propaganda",
                    "label_sentiment": "negative",
                    "label_notes": "missing",
                },
            ],
        )

        report = import_csv_calibration_labels(csv_path)
        assert report["matched_rows"] == 1
        assert report["imported_rows"] == 1
        assert report["unmatched_rows"] == 1
        assert report["unmatched_examples"][0]["event_id"] == "evt-missing"

    def test_spearman_rank_correlation_known_fixture(self):
        from app.services.nti_calibration import spearman_rank_correlation

        assert spearman_rank_correlation([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
        assert spearman_rank_correlation([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)

    def test_suggestions_available_after_csv_import(self, tmp_path, monkeypatch):
        self._bootstrap_env(tmp_path, monkeypatch)
        from app.services.nti_calibration import import_csv_calibration_labels, suggest_weight_adjustments

        rows = []
        for idx in range(10):
            narrative_id = str(idx + 1)
            event_id = f"evt-{idx + 1}"
            self._seed_nti_event_pair(narrative_id, event_id, 15.0, "LOW")
            rows.append(
                {
                    "event_id": event_id,
                    "label_risk_score": "high",
                    "label_narrative_type": "propaganda",
                    "label_sentiment": "negative",
                    "label_notes": "under-scored",
                }
            )

        csv_path = tmp_path / "suggestions.csv"
        self._write_labels_csv(csv_path, rows)
        import_csv_calibration_labels(csv_path)

        suggestion = suggest_weight_adjustments()
        assert suggestion["suggested_weights"] is not None

    def test_cli_labels_mode_reports_without_saving_or_activating(self, tmp_path, monkeypatch, capsys):
        self._bootstrap_env(tmp_path, monkeypatch)
        self._seed_nti_event_pair("1", "evt-1", 30.0, "MEDIUM")
        csv_path = tmp_path / "cli.csv"
        self._write_labels_csv(
            csv_path,
            [
                {
                    "event_id": "evt-1",
                    "label_risk_score": "medium",
                    "label_narrative_type": "neutral",
                    "label_sentiment": "neutral",
                    "label_notes": "cli path",
                }
            ],
        )

        monkeypatch.setattr(sys, "argv", ["nti_calibration.py", "--labels", str(csv_path)])
        with patch("app.services.nti_calibration.save_weight_set") as save_mock, patch(
            "app.services.nti_calibration.activate_weight_set"
        ) as activate_mock:
            runpy.run_path("scripts/nti_calibration.py", run_name="__main__")

        output = capsys.readouterr().out
        assert "NTI CSV Calibration Report" in output
        save_mock.assert_not_called()
        activate_mock.assert_not_called()
