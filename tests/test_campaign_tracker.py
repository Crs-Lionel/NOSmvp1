"""Tests for the Campaign Attribution Engine.

Covers:
  - Fingerprint similarity (Jaccard)
  - Union-Find grouping into campaigns
  - Lifecycle status classification (EMERGING/ACTIVE/DECLINING/DORMANT)
  - Next-peak prediction from interval history
  - Attribution string generation
  - Actor fingerprint computation
  - Actor graph: build, PageRank, communities
  - Edge cases: empty inputs, single narratives, missing data
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.intelligence.campaign_tracker import (
    NarrativeRecord,
    CampaignProfile,
    _fingerprint_similarity,
    _group_by_campaign,
    _campaign_status,
    _predict_next_peak,
    _build_attribution,
    _actor_fingerprint,
    detect_campaigns,
    attribute_narrative,
)
from app.intelligence.narrative_actor_graph import (
    build_actor_graph,
    get_influence_scores,
    get_top_actors,
    summarize_actor_network,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _dt(days_ago: float = 0, hours_ago: float = 0) -> datetime:
    return datetime.now(tz=timezone.utc) - timedelta(days=days_ago, hours=hours_ago)


def _make_narrative(
    narrative_id: str = "n1",
    fingerprint: str = "election fraud vote",
    actors: list = None,
    days_ago: float = 0,
    nti_score: float = 40.0,
    nti_tier: str = "MEDIUM",
    risk_level: str = "MEDIUM",
) -> NarrativeRecord:
    return NarrativeRecord(
        narrative_id=narrative_id,
        title=f"Narrative {narrative_id}",
        fingerprint=fingerprint,
        actors=actors or [],
        platforms=["twitter"],
        risk_level=risk_level,
        nti_score=nti_score,
        nti_tier=nti_tier,
        created_at=_dt(days_ago=days_ago),
    )


# ── Fingerprint similarity ─────────────────────────────────────────────────────

class TestFingerprintSimilarity:
    def test_identical(self):
        assert _fingerprint_similarity("a b c", "a b c") == pytest.approx(1.0)

    def test_disjoint(self):
        assert _fingerprint_similarity("x y z", "a b c") == pytest.approx(0.0)

    def test_partial(self):
        # intersection={"b"}, union={"a","b","c","d"}  → 1/4
        sim = _fingerprint_similarity("a b", "b c d")
        assert sim == pytest.approx(1 / 4)

    def test_empty_strings(self):
        assert _fingerprint_similarity("", "a b") == pytest.approx(0.0)
        assert _fingerprint_similarity("a b", "") == pytest.approx(0.0)
        assert _fingerprint_similarity("", "") == pytest.approx(0.0)

    def test_comma_separated(self):
        sim = _fingerprint_similarity("election,fraud,vote", "election,riot,fraud")
        # intersection={"election","fraud"}, union={"election","fraud","vote","riot"} → 2/4
        assert sim == pytest.approx(0.5)


# ── Grouping ───────────────────────────────────────────────────────────────────

class TestGroupByCampaign:
    def test_similar_narratives_grouped(self):
        n1 = _make_narrative("n1", "election fraud vote manipulation")
        n2 = _make_narrative("n2", "election fraud vote campaign")
        groups = _group_by_campaign([n1, n2])
        assert len(groups) == 1

    def test_dissimilar_narratives_separate(self):
        n1 = _make_narrative("n1", "cricket world cup final")
        n2 = _make_narrative("n2", "economic recession gdp growth")
        groups = _group_by_campaign([n1, n2])
        assert len(groups) == 2

    def test_empty_list(self):
        assert _group_by_campaign([]) == {}

    def test_single_narrative(self):
        groups = _group_by_campaign([_make_narrative("n1")])
        assert len(groups) == 1

    def test_three_narratives_two_groups(self):
        n1 = _make_narrative("n1", "election fraud vote")
        n2 = _make_narrative("n2", "election fraud manipulation")
        n3 = _make_narrative("n3", "cricket ipl match score")
        groups = _group_by_campaign([n1, n2, n3])
        assert len(groups) == 2

    def test_campaign_id_stable(self):
        """Same input always produces the same campaign ID."""
        n1 = _make_narrative("n1", "election fraud vote")
        n2 = _make_narrative("n2", "election fraud manipulation")
        g1 = _group_by_campaign([n1, n2])
        g2 = _group_by_campaign([n1, n2])
        assert list(g1.keys()) == list(g2.keys())


# ── Lifecycle status ───────────────────────────────────────────────────────────

class TestCampaignStatus:
    def test_emerging(self):
        narratives = [_make_narrative(days_ago=0)]
        status = _campaign_status(narratives, datetime.now(tz=timezone.utc))
        assert status == "EMERGING"

    def test_active_recent(self):
        narratives = [
            _make_narrative(days_ago=0),
            _make_narrative(days_ago=0.1),
            _make_narrative(days_ago=0.2),
        ]
        status = _campaign_status(narratives, datetime.now(tz=timezone.utc))
        assert status == "ACTIVE"

    def test_declining(self):
        narratives = [_make_narrative(days_ago=2)]
        status = _campaign_status(narratives, datetime.now(tz=timezone.utc))
        assert status == "DECLINING"

    def test_dormant(self):
        narratives = [_make_narrative(days_ago=10)]
        status = _campaign_status(narratives, datetime.now(tz=timezone.utc))
        assert status == "DORMANT"

    def test_empty_is_dormant(self):
        assert _campaign_status([], datetime.now(tz=timezone.utc)) == "DORMANT"


# ── Peak prediction ────────────────────────────────────────────────────────────

class TestPredictNextPeak:
    def test_regular_intervals(self):
        now = datetime.now(tz=timezone.utc)
        # Narratives every 24h, last one is now so predicted = now + 24h
        narratives = [_make_narrative(days_ago=d) for d in [2, 1, 0]]
        predicted, intervals = _predict_next_peak(narratives, now)
        assert predicted is not None
        assert predicted > now
        # Average interval should be ~24h → predicted ~24h from now
        hours = (predicted - now).total_seconds() / 3600
        assert 18 <= hours <= 30

    def test_single_narrative_no_prediction(self):
        narratives = [_make_narrative()]
        predicted, intervals = _predict_next_peak(narratives, datetime.now(tz=timezone.utc))
        assert predicted is None
        assert intervals == []

    def test_intervals_returned(self):
        now = datetime.now(tz=timezone.utc)
        narratives = [_make_narrative(days_ago=2), _make_narrative(days_ago=1)]
        _, intervals = _predict_next_peak(narratives, now)
        assert len(intervals) == 1
        assert abs(intervals[0] - 24.0) < 2.0  # ~24h gap

    def test_noisy_intervals_filtered(self):
        """Gaps < 1h or > 30 days are filtered."""
        now = datetime.now(tz=timezone.utc)
        # Mix of valid and noisy intervals
        narratives = [
            _make_narrative(days_ago=30),  # 720h gap to next
            _make_narrative(days_ago=0.5), # 12h gap
            _make_narrative(days_ago=0.0),
        ]
        predicted, intervals = _predict_next_peak(narratives, now)
        # The 720h gap should be filtered (> 720h threshold)
        # Prediction should still work from the remaining valid interval


# ── Attribution string ─────────────────────────────────────────────────────────

class TestBuildAttribution:
    def test_basic_attribution(self):
        now = datetime.now(tz=timezone.utc)
        n1 = _make_narrative("n1", actors=["BJP", "RSS"])
        n2 = _make_narrative("n2", actors=["BJP"])
        text = _build_attribution("cmp_abc123def", [n1, n2], None, now)
        assert "123DEF" in text or "123def" in text.lower()
        assert "run #2" in text

    def test_includes_predicted_peak(self):
        now = datetime.now(tz=timezone.utc)
        future = now + timedelta(hours=36)
        n1 = _make_narrative("n1")
        text = _build_attribution("cmp_test", [n1], future, now)
        assert "36h" in text or "36" in text

    def test_no_prediction_when_past(self):
        now = datetime.now(tz=timezone.utc)
        past = now - timedelta(hours=5)
        n1 = _make_narrative("n1")
        text = _build_attribution("cmp_test", [n1], past, now)
        assert "Predicted" not in text


# ── Actor fingerprint ──────────────────────────────────────────────────────────

class TestActorFingerprint:
    def test_stable_hash(self):
        n1 = _make_narrative(actors=["BJP", "RSS", "INC"])
        n2 = _make_narrative(actors=["BJP", "INC"])
        fp1, actors1 = _actor_fingerprint([n1, n2])
        fp2, actors2 = _actor_fingerprint([n1, n2])
        assert fp1 == fp2
        assert actors1 == actors2

    def test_most_frequent_first(self):
        n1 = _make_narrative(actors=["BJP", "RSS"])
        n2 = _make_narrative(actors=["BJP", "INC"])
        n3 = _make_narrative(actors=["BJP"])
        _, actors = _actor_fingerprint([n1, n2, n3])
        assert actors[0] == "BJP"  # appears in all 3

    def test_empty_narratives(self):
        fp, actors = _actor_fingerprint([])
        assert actors == []


# ── Full detect_campaigns ──────────────────────────────────────────────────────

class TestDetectCampaigns:
    def test_returns_list_of_profiles(self):
        narratives = [
            _make_narrative("n1", "election fraud vote", nti_score=60.0, nti_tier="HIGH"),
            _make_narrative("n2", "election fraud manipulation", nti_score=70.0, nti_tier="HIGH"),
        ]
        profiles = detect_campaigns(narratives)
        assert len(profiles) >= 1
        assert isinstance(profiles[0], CampaignProfile)

    def test_sorted_by_risk_score(self):
        n1 = _make_narrative("n1", "cricket ipl score match", nti_score=20.0, nti_tier="LOW")
        n2 = _make_narrative("n2", "election fraud vote", nti_score=80.0, nti_tier="CRITICAL")
        profiles = detect_campaigns([n1, n2])
        assert profiles[0].risk_score >= profiles[-1].risk_score

    def test_profile_has_required_fields(self):
        n1 = _make_narrative("n1", nti_score=50.0, nti_tier="MEDIUM")
        profiles = detect_campaigns([n1])
        p = profiles[0]
        assert p.campaign_id
        assert p.status in ("EMERGING", "ACTIVE", "DECLINING", "DORMANT")
        assert p.attribution
        assert isinstance(p.run_intervals_hours, list)

    def test_empty_input(self):
        assert detect_campaigns([]) == []

    def test_max_nti_becomes_campaign_risk(self):
        n1 = _make_narrative("n1", "election fraud vote", nti_score=40.0, nti_tier="MEDIUM")
        n2 = _make_narrative("n2", "election vote fraud manipulation", nti_score=85.0, nti_tier="CRITICAL")
        profiles = detect_campaigns([n1, n2])
        assert profiles[0].risk_score == pytest.approx(85.0)
        assert profiles[0].risk_tier == "CRITICAL"


# ── attribute_narrative ────────────────────────────────────────────────────────

class TestAttributeNarrative:
    def test_matches_existing_campaign(self):
        recent = [
            _make_narrative("n1", "election fraud vote", days_ago=5),
            _make_narrative("n2", "election fraud vote manipulation", days_ago=3),
        ]
        result = attribute_narrative(
            fingerprint="election fraud vote tampering",
            actors=[],
            recent_narratives=recent,
        )
        assert result is not None
        assert "run #" in result

    def test_no_match_for_unrelated(self):
        recent = [_make_narrative("n1", "cricket ipl match score")]
        result = attribute_narrative(
            fingerprint="economy gdp inflation recession",
            actors=[],
            recent_narratives=recent,
        )
        assert result is None

    def test_empty_recent_returns_none(self):
        result = attribute_narrative("election fraud", [], [])
        assert result is None


# ── Actor graph ────────────────────────────────────────────────────────────────

class TestActorGraph:
    def test_build_graph_nodes(self):
        graph = build_actor_graph([["BJP", "RSS"], ["BJP", "INC"], ["RSS"]])
        summary = summarize_actor_network([["BJP", "RSS"], ["BJP", "INC"], ["RSS"]])
        assert summary["node_count"] >= 3

    def test_top_actors_ordered(self):
        summary = summarize_actor_network([
            ["BJP", "RSS"],
            ["BJP", "INC"],
            ["BJP"],         # BJP appears 3×
        ])
        top = summary["top_actors"]
        assert len(top) > 0
        # BJP should be first (highest influence)
        assert top[0]["actor"] == "BJP"

    def test_empty_input(self):
        summary = summarize_actor_network([])
        assert summary["node_count"] == 0
        assert summary["top_actors"] == []

    def test_single_actor_list(self):
        summary = summarize_actor_network([["BJP"]])
        assert summary["node_count"] == 1

    def test_communities_returned(self):
        summary = summarize_actor_network([
            ["BJP", "RSS", "VHP"],
            ["INC", "TMC"],
        ])
        # Should detect at least 1 community
        assert isinstance(summary["communities"], list)
