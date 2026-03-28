import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def _setup_tenant_db(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("MULTI_TENANT", "true")

    from app.config import settings as settings_module
    import app.storage.database as database_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)
    database_module = importlib.reload(database_module)
    database_module.init_db()
    return database_module


def test_approval_queue_is_tenant_scoped(monkeypatch):
    database_module = _setup_tenant_db(monkeypatch, "approval_tenant")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.services.approval_queue as approval_module

    approval_module = importlib.reload(approval_module)
    conn = database_module.get_connection()
    now = datetime.now(timezone.utc).isoformat()

    with TenantScope("tenant-a"):
        narrative_a = create_narrative_record(label="Tenant A", posts=["a"])
        response_a = create_response_record(narrative_id=narrative_a, response_text="A response")
        conn.execute(
            """
            INSERT INTO content_formats
            (narrative_id, response_id, format_type, content, char_count, quality_score, approval_status, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (narrative_a, response_a, "social_post", "A format", 8, 0.9, "PENDING", now, "tenant-a"),
        )

    with TenantScope("tenant-b"):
        narrative_b = create_narrative_record(label="Tenant B", posts=["b"])
        response_b = create_response_record(narrative_id=narrative_b, response_text="B response")
        conn.execute(
            """
            INSERT INTO content_formats
            (narrative_id, response_id, format_type, content, char_count, quality_score, approval_status, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (narrative_b, response_b, "social_post", "B format", 8, 0.8, "PENDING", now, "tenant-b"),
        )
    conn.commit()

    with TenantScope("tenant-a"):
        pending = approval_module.get_pending_approvals()
        assert len(pending) == 1
        assert pending[0]["narrative_label"] == "Tenant A"
        assert approval_module.approve_format(pending[0]["format_id"], analyst_id="alice")
        assert approval_module.approve_format(999999, analyst_id="alice") is False

    format_b_id = conn.execute(
        "SELECT id FROM content_formats WHERE tenant_id = ?",
        ("tenant-b",),
    ).fetchone()[0]
    with TenantScope("tenant-a"):
        assert approval_module.reject_format(format_b_id, analyst_id="alice") is False

    status_a = conn.execute(
        "SELECT approval_status FROM generated_responses WHERE tenant_id = ?",
        ("tenant-a",),
    ).fetchone()[0]
    status_b = conn.execute(
        "SELECT approval_status FROM generated_responses WHERE tenant_id = ?",
        ("tenant-b",),
    ).fetchone()[0]
    assert status_a == "APPROVED"
    assert status_b == "PENDING"


def test_roi_and_effectiveness_are_tenant_scoped(monkeypatch):
    database_module = _setup_tenant_db(monkeypatch, "roi_tenant")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import (
        create_deployment_record,
        create_narrative_record,
        create_response_record,
    )
    import app.services.response_effectiveness as effectiveness_module
    import app.services.roi_metrics as roi_module

    effectiveness_module = importlib.reload(effectiveness_module)
    roi_module = importlib.reload(roi_module)
    conn = database_module.get_connection()
    now = datetime.now(timezone.utc).isoformat()

    with TenantScope("tenant-a"):
        narrative_a = create_narrative_record(label="Tenant A", posts=["a"], risk_level="HIGH")
        response_a = create_response_record(narrative_id=narrative_a, response_text="resp a")
        create_deployment_record(narrative_id=narrative_a, response_id=response_a, channel="webhook")
        conn.execute(
            "UPDATE response_deployments SET deployment_status=?, reach_estimate=?, tenant_id=? WHERE response_id=?",
            ("evaluated:effective:pre=2.0000:post=0.8000:delta=-1.2000", 100, "tenant-a", response_a),
        )
        conn.execute(
            """
            INSERT INTO roi_snapshots
            (pipeline_run_id, narratives_detected, narratives_deployed, mttd_minutes, mttr_minutes,
             effectiveness_rate, total_reach, critical_count, high_count, computed_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("run-a", 1, 1, 10.0, 20.0, 1.0, 100, 0, 1, now, "tenant-a"),
        )

    with TenantScope("tenant-b"):
        narrative_b = create_narrative_record(label="Tenant B", posts=["b"], risk_level="LOW")
        response_b = create_response_record(narrative_id=narrative_b, response_text="resp b")
        create_deployment_record(narrative_id=narrative_b, response_id=response_b, channel="webhook")
        conn.execute(
            "UPDATE response_deployments SET deployment_status=?, reach_estimate=?, tenant_id=? WHERE response_id=?",
            ("evaluated:ineffective:pre=0.5000:post=1.2000:delta=0.7000", 200, "tenant-b", response_b),
        )
        conn.execute(
            """
            INSERT INTO roi_snapshots
            (pipeline_run_id, narratives_detected, narratives_deployed, mttd_minutes, mttr_minutes,
             effectiveness_rate, total_reach, critical_count, high_count, computed_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("run-b", 1, 1, 30.0, 40.0, 0.0, 200, 0, 0, now, "tenant-b"),
        )
    conn.commit()

    with TenantScope("tenant-a"):
        summary = effectiveness_module.get_effectiveness_summary()
        latest = roi_module.get_latest_roi()
        trend = roi_module.get_roi_trend(limit=10)

    assert summary["total_evaluated"] == 1
    assert summary["effective"] == 1
    assert latest["pipeline_run_id"] == "run-a"
    assert [row["pipeline_run_id"] for row in trend] == ["run-a"]


def test_trajectory_tracker_is_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "trajectory_tenant")

    from app.services.tenant_context import TenantScope
    import app.services.trajectory_tracker as trajectory_module

    trajectory_module = importlib.reload(trajectory_module)

    with TenantScope("tenant-a"):
        trajectory_module.record_snapshot(101, "pre_deploy", nti_score=50.0, velocity=1.2)

    with TenantScope("tenant-b"):
        trajectory_module.record_snapshot(101, "pre_deploy", nti_score=90.0, velocity=2.4)

    with TenantScope("tenant-a"):
        traj_a = trajectory_module.get_trajectory(101)

    with TenantScope("tenant-b"):
        traj_b = trajectory_module.get_trajectory(101)

    assert len(traj_a) == 1
    assert len(traj_b) == 1
    assert traj_a[0]["nti_score"] == 50.0
    assert traj_b[0]["nti_score"] == 90.0


def test_entity_repository_is_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "entity_tenant")

    from app.services.tenant_context import TenantScope
    import app.storage.entity_repository as entity_module

    entity_module = importlib.reload(entity_module)

    entity = {
        "id": "entity-1",
        "text": "Acme Corp",
        "name_normalized": "acme corp",
        "type": "ORG",
    }

    with TenantScope("tenant-a"):
        entity_module.store_entities_for_event("evt-a", [entity], "2026-03-21T00:00:00+00:00")

    with TenantScope("tenant-b"):
        entity_module.store_entities_for_event("evt-b", [entity], "2026-03-21T00:00:00+00:00")

    with TenantScope("tenant-a"):
        top_a = entity_module.get_top_entities()
        count_a = entity_module.count_entities()

    with TenantScope("tenant-b"):
        top_b = entity_module.get_top_entities()
        count_b = entity_module.count_entities()

    assert count_a == 1
    assert count_b == 1
    assert top_a[0]["name"] == "Acme Corp"
    assert top_b[0]["name"] == "Acme Corp"


def test_source_reliability_is_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "source_rel_tenant")

    from app.services.tenant_context import TenantScope
    import app.services.source_reliability as rel_module

    rel_module = importlib.reload(rel_module)

    with TenantScope("tenant-a"):
        rel_module.record_published("shared_source", count=3)
        rel_module.record_corroboration("shared_source", corroborated=True)

    with TenantScope("tenant-b"):
        rel_module.record_published("shared_source", count=1)
        rel_module.record_corroboration("shared_source", corroborated=False)

    with TenantScope("tenant-a"):
        rel_a = rel_module.get_reliability("shared_source")

    with TenantScope("tenant-b"):
        rel_b = rel_module.get_reliability("shared_source")

    assert rel_a["total_published"] == 4
    assert rel_a["corroborated"] == 1
    assert rel_b["total_published"] == 2
    assert rel_b["contradicted"] == 1


def test_nti_history_is_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "nti_tenant")

    from app.services.tenant_context import TenantScope
    from app.intelligence.nti import NTIResult, persist_nti_score, get_nti_score, list_nti_scores
    from datetime import datetime, timezone

    result_a = NTIResult(
        nti=80.0,
        confidence=0.9,
        tier="CRITICAL",
        drivers=[],
        missing_signals=[],
        weight_set_name="test",
        computed_at=datetime.now(timezone.utc),
    )
    result_b = NTIResult(
        nti=20.0,
        confidence=0.8,
        tier="LOW",
        drivers=[],
        missing_signals=[],
        weight_set_name="test",
        computed_at=datetime.now(timezone.utc),
    )

    with TenantScope("tenant-a"):
        persist_nti_score("narr-1", result_a)

    with TenantScope("tenant-b"):
        persist_nti_score("narr-1", result_b)

    with TenantScope("tenant-a"):
        score_a = get_nti_score("narr-1")
        list_a = list_nti_scores(limit=10)

    with TenantScope("tenant-b"):
        score_b = get_nti_score("narr-1")
        list_b = list_nti_scores(limit=10)

    assert score_a["tier"] == "CRITICAL"
    assert score_b["tier"] == "LOW"
    assert len(list_a) == 1
    assert len(list_b) == 1


def test_nti_weight_sets_are_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "nti_weights_tenant")

    from app.services.tenant_context import TenantScope
    import app.services.nti_calibration as calibration_module

    calibration_module = importlib.reload(calibration_module)

    weights_a = {
        "cib": 0.35,
        "velocity": 0.25,
        "source_unreliability": 0.15,
        "actor_risk": 0.15,
        "platform_spread": 0.10,
    }
    weights_b = {
        "cib": 0.20,
        "velocity": 0.30,
        "source_unreliability": 0.20,
        "actor_risk": 0.20,
        "platform_spread": 0.10,
    }

    with TenantScope("tenant-a"):
        assert calibration_module.save_weight_set("pilot", weights_a, activate=True)
        active_weights_a, active_name_a = calibration_module.get_active_weights()
        listed_a = calibration_module.list_weight_sets()

    with TenantScope("tenant-b"):
        assert calibration_module.save_weight_set("pilot", weights_b, activate=True)
        active_weights_b, active_name_b = calibration_module.get_active_weights()
        listed_b = calibration_module.list_weight_sets()

    assert active_name_a == "pilot"
    assert active_name_b == "pilot"
    assert active_weights_a == weights_a
    assert active_weights_b == weights_b
    assert len(listed_a) == 1
    assert len(listed_b) == 1
    assert listed_a[0]["weights"] == weights_a
    assert listed_b[0]["weights"] == weights_b


def test_actor_registry_is_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "actor_tenant")

    from app.services.tenant_context import TenantScope
    import app.intelligence.actor_registry as actor_module

    actor_module = importlib.reload(actor_module)

    with TenantScope("tenant-a"):
        actor_module.upsert_actors(["Jane Doe"], narrative_id=1, platform="rss", cib_flagged=True)

    with TenantScope("tenant-b"):
        actor_module.upsert_actors(["Jane Doe"], narrative_id=2, platform="reddit", cib_flagged=False)

    with TenantScope("tenant-a"):
        actor_a = actor_module.get_actor_by_name("Jane Doe")
        actors_a = actor_module.get_high_risk_actors(min_tier="LOW", limit=10)

    with TenantScope("tenant-b"):
        actor_b = actor_module.get_actor_by_name("Jane Doe")
        actors_b = actor_module.get_high_risk_actors(min_tier="LOW", limit=10)

    assert actor_a is not None
    assert actor_b is not None
    assert actor_a["cib_count"] == 1
    assert actor_b["cib_count"] == 0
    assert len(actors_a) == 1
    assert len(actors_b) == 1


def test_campaign_profiles_are_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "campaign_tenant")

    from app.services.tenant_context import TenantScope
    from app.intelligence.campaign_tracker import CampaignProfile, get_active_campaigns, persist_campaigns
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    profile = CampaignProfile(
        campaign_id="cmp_shared",
        title="Shared Campaign",
        status="ACTIVE",
        risk_score=80.0,
        risk_tier="CRITICAL",
        narrative_count=2,
        actor_fingerprint="actors",
        top_actors=["Jane Doe"],
        platforms=["rss"],
        first_seen=now,
        last_seen=now,
        run_intervals_hours=[24.0],
        predicted_next_peak=None,
        attribution="test attribution",
    )

    with TenantScope("tenant-a"):
        persist_campaigns([profile])

    profile_b = CampaignProfile(**{**profile.__dict__, "risk_score": 20.0, "risk_tier": "LOW"})
    with TenantScope("tenant-b"):
        persist_campaigns([profile_b])

    with TenantScope("tenant-a"):
        active_a = get_active_campaigns(limit=10)

    with TenantScope("tenant-b"):
        active_b = get_active_campaigns(limit=10)

    assert len(active_a) == 1
    assert len(active_b) == 1
    assert active_a[0]["risk_tier"] == "CRITICAL"
    assert active_b[0]["risk_tier"] == "LOW"


def test_operational_repositories_are_tenant_scoped(monkeypatch):
    _setup_tenant_db(monkeypatch, "ops_tenant")

    from app.services.tenant_context import TenantScope
    import app.storage.audit_repository as audit_module
    import app.storage.dead_letter_repository as dead_letter_module
    import app.storage.run_history_repository as run_history_module

    audit_module = importlib.reload(audit_module)
    dead_letter_module = importlib.reload(dead_letter_module)
    run_history_module = importlib.reload(run_history_module)
    now = datetime.now(timezone.utc)

    with TenantScope("tenant-a"):
        run_history_module.record_collector_run("rss", "success", now, now)
        dead_letter_module.record_dead_letter("raw", {"content": "a"}, "boom-a", "clean_worker")
        audit_module.record_audit_event(
            actor_type="api_key",
            actor_id="alice",
            role="admin",
            action="read",
            status="success",
            resource="audit_log",
        )

    with TenantScope("tenant-b"):
        run_history_module.record_collector_run("reddit", "failed", now, now, "boom-b")
        dead_letter_module.record_dead_letter("raw", {"content": "b"}, "boom-b", "clean_worker")
        audit_module.record_audit_event(
            actor_type="api_key",
            actor_id="bob",
            role="viewer",
            action="read",
            status="denied",
            resource="audit_log",
        )

    with TenantScope("tenant-a"):
        runs_a, total_runs_a = run_history_module.get_recent_collector_runs(limit=10)
        dead_letters_a, total_dead_letters_a = dead_letter_module.get_recent_dead_letters(limit=10)
        audit_a, total_audit_a = audit_module.get_recent_audit_events(limit=10)
        run_summary_a = run_history_module.get_run_summary(hours=24)
        dead_letter_count_a = dead_letter_module.get_dead_letter_count()
        audit_summary_a = audit_module.get_audit_summary(hours=24)

    with TenantScope("tenant-b"):
        runs_b, total_runs_b = run_history_module.get_recent_collector_runs(limit=10)
        dead_letters_b, total_dead_letters_b = dead_letter_module.get_recent_dead_letters(limit=10)
        audit_b, total_audit_b = audit_module.get_recent_audit_events(limit=10)
        run_summary_b = run_history_module.get_run_summary(hours=24)
        dead_letter_count_b = dead_letter_module.get_dead_letter_count()
        audit_summary_b = audit_module.get_audit_summary(hours=24)

    assert total_runs_a == 1
    assert total_runs_b == 1
    assert runs_a.iloc[0]["collector_name"] == "rss"
    assert runs_b.iloc[0]["collector_name"] == "reddit"
    assert total_dead_letters_a == 1
    assert total_dead_letters_b == 1
    assert dead_letters_a.iloc[0]["error_message"] == "boom-a"
    assert dead_letters_b.iloc[0]["error_message"] == "boom-b"
    assert total_audit_a == 1
    assert total_audit_b == 1
    assert audit_a.iloc[0]["actor_id"] == "alice"
    assert audit_b.iloc[0]["actor_id"] == "bob"
    assert run_summary_a["failed_runs"] == 0
    assert run_summary_b["failed_runs"] == 1
    assert dead_letter_count_a == 1
    assert dead_letter_count_b == 1
    assert audit_summary_a["denied_events"] == 0
    assert audit_summary_b["denied_events"] == 1


def test_briefs_actor_network_and_pending_formats_are_tenant_scoped(monkeypatch):
    database_module = _setup_tenant_db(monkeypatch, "analyst_views_tenant")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.intelligence.actor_registry as actor_module
    import app.intelligence.analyst_brief as brief_module
    import app.intelligence.actor_network as network_module
    import app.intelligence.nti as nti_module
    import app.response.content_generator as content_module
    from app.intelligence.nti import NTIResult

    actor_module = importlib.reload(actor_module)
    brief_module = importlib.reload(brief_module)
    network_module = importlib.reload(network_module)
    nti_module = importlib.reload(nti_module)
    content_module = importlib.reload(content_module)

    now = datetime.now(timezone.utc)

    with TenantScope("tenant-a"):
        narrative_a = create_narrative_record(label='{"narrative_title":"Tenant A"}', posts=["post a"], actors=["Alice"], risk_level="HIGH")
        response_a = create_response_record(narrative_id=narrative_a, response_text="resp a")
        actor_module.upsert_actors(["Alice"], narrative_id=narrative_a, platform="rss", cib_flagged=True)
        nti_module.persist_nti_score(
            str(narrative_a),
            NTIResult(
                nti=75.0,
                confidence=0.9,
                tier="HIGH",
                drivers=[],
                missing_signals=[],
                weight_set_name="test",
                computed_at=now,
            ),
        )
        content_module._persist_format(
            narrative_id=narrative_a,
            response_id=response_a,
            format_type="social_post",
            content="tenant a format",
            word_count=3,
            char_count=15,
            quality_score=0.8,
        )

    with TenantScope("tenant-b"):
        narrative_b = create_narrative_record(label='{"narrative_title":"Tenant B"}', posts=["post b"], actors=["Bob"], risk_level="LOW")
        response_b = create_response_record(narrative_id=narrative_b, response_text="resp b")
        actor_module.upsert_actors(["Bob"], narrative_id=narrative_b, platform="reddit", cib_flagged=False)
        nti_module.persist_nti_score(
            str(narrative_b),
            NTIResult(
                nti=20.0,
                confidence=0.7,
                tier="LOW",
                drivers=[],
                missing_signals=[],
                weight_set_name="test",
                computed_at=now,
            ),
        )
        content_module._persist_format(
            narrative_id=narrative_b,
            response_id=response_b,
            format_type="social_post",
            content="tenant b format",
            word_count=3,
            char_count=15,
            quality_score=0.4,
        )

    with TenantScope("tenant-a"):
        brief_a = brief_module.generate_brief(narrative_a)
        brief_cross = brief_module.generate_brief(narrative_b)
        latest_a = brief_module.get_latest_brief(narrative_a)
        pending_a = content_module.get_pending_formats(limit=10)
        formats_a = content_module.get_formats_for_narrative(narrative_a)
        network_a = network_module.build_actor_network(top_n_actors=10)

    with TenantScope("tenant-b"):
        brief_b = brief_module.generate_brief(narrative_b)
        pending_b = content_module.get_pending_formats(limit=10)
        formats_b = content_module.get_formats_for_narrative(narrative_b)
        network_b = network_module.build_actor_network(top_n_actors=10)

    assert brief_a is not None
    assert brief_b is not None
    assert brief_cross is None
    assert latest_a is not None
    assert latest_a["headline"]["title"] == "Tenant A"
    assert len(pending_a) == 1
    assert len(pending_b) == 1
    assert pending_a[0]["content"] == "tenant a format"
    assert pending_b[0]["content"] == "tenant b format"
    assert len(formats_a) == 1
    assert len(formats_b) == 1
    assert network_a["total_actors"] == 1
    assert network_b["total_actors"] == 1
    assert network_a["nodes"][0]["label"] == "alice"
    assert network_b["nodes"][0]["label"] == "bob"
    conn = database_module.get_connection()
    brief_tenants = {
        row[0]
        for row in conn.execute("SELECT tenant_id FROM analyst_briefs").fetchall()
    }
    assert brief_tenants == {"tenant-a", "tenant-b"}


def test_ab_testing_and_framing_hints_are_tenant_scoped(monkeypatch):
    database_module = _setup_tenant_db(monkeypatch, "ab_tenant")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.response.content_generator as content_module
    import app.services.ab_testing as ab_module

    content_module = importlib.reload(content_module)
    ab_module = importlib.reload(ab_module)

    with TenantScope("tenant-a"):
        narrative_a = create_narrative_record(label="Tenant A", posts=["a"], actors=["alice"], risk_level="HIGH")
        response_a = create_response_record(narrative_id=narrative_a, response_text="resp a")
        format_a1 = content_module._persist_format(
            narrative_id=narrative_a,
            response_id=response_a,
            format_type="social_post",
            content="Tenant A variant A. This is a longer framing sentence.",
            word_count=9,
            char_count=49,
            quality_score=0.8,
        )
        format_a2 = content_module._persist_format(
            narrative_id=narrative_a,
            response_id=response_a,
            format_type="social_post",
            content="Tenant A variant B. Another longer framing sentence.",
            word_count=8,
            char_count=50,
            quality_score=0.7,
        )
        test_a = ab_module.create_test(narrative_a, format_a1, format_a2, "webhook", "logfile")
        ab_module.record_result(test_a, "A", impressions=100, engagements=20)
        ab_module.record_result(test_a, "B", impressions=100, engagements=5)
        ab_module.compute_winner(test_a)
        applied_a = ab_module.apply_learning(test_a)
        hints_a = ab_module.get_framing_hints(narrative_a, "social_post")
        summary_a = ab_module.get_test_summary(test_a)
        list_a = ab_module.list_tests(narrative_a)

    with TenantScope("tenant-b"):
        narrative_b = create_narrative_record(label="Tenant B", posts=["b"], actors=["bob"], risk_level="LOW")
        response_b = create_response_record(narrative_id=narrative_b, response_text="resp b")
        format_b1 = content_module._persist_format(
            narrative_id=narrative_b,
            response_id=response_b,
            format_type="social_post",
            content="Tenant B variant A. Unique sentence for tenant B.",
            word_count=9,
            char_count=47,
            quality_score=0.6,
        )
        format_b2 = content_module._persist_format(
            narrative_id=narrative_b,
            response_id=response_b,
            format_type="social_post",
            content="Tenant B variant B. Different unique sentence.",
            word_count=8,
            char_count=44,
            quality_score=0.5,
        )
        test_b = ab_module.create_test(narrative_b, format_b1, format_b2, "webhook", "logfile")
        ab_module.record_result(test_b, "A", impressions=10, engagements=1)
        ab_module.record_result(test_b, "B", impressions=10, engagements=9)
        ab_module.compute_winner(test_b)
        hints_b = ab_module.get_framing_hints(narrative_b, "social_post")
        summary_b = ab_module.get_test_summary(test_b)
        list_b = ab_module.list_tests(narrative_b)
        cross_summary = ab_module.get_test_summary(test_a)

    assert applied_a["status"] == "applied"
    assert len(hints_a) == 1
    assert hints_b == []
    assert len(summary_a["assignments"]) == 2
    assert len(summary_b["assignments"]) == 2
    assert len(cross_summary["assignments"]) == 0
    assert len(list_a) == 1
    assert len(list_b) == 1
    conn = database_module.get_connection()
    hint_tenants = {
        row[0]
        for row in conn.execute("SELECT tenant_id FROM prompt_framing_hints").fetchall()
    }
    assert hint_tenants == {"tenant-a"}


def test_deployment_engine_loads_only_current_tenant_formats(monkeypatch):
    _setup_tenant_db(monkeypatch, "deployment_tenant")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.response.content_generator as content_module
    from app.deployment.deployment_engine import DeploymentEngine

    content_module = importlib.reload(content_module)

    with TenantScope("tenant-a"):
        narrative_a = create_narrative_record(label="Tenant A", posts=["a"], risk_level="HIGH")
        response_a = create_response_record(narrative_id=narrative_a, response_text="resp a")
        format_a = content_module._persist_format(
            narrative_id=narrative_a,
            response_id=response_a,
            format_type="social_post",
            content="tenant a approved",
            word_count=3,
            char_count=17,
            quality_score=0.9,
        )

    with TenantScope("tenant-b"):
        narrative_b = create_narrative_record(label="Tenant B", posts=["b"], risk_level="LOW")
        response_b = create_response_record(narrative_id=narrative_b, response_text="resp b")
        format_b = content_module._persist_format(
            narrative_id=narrative_b,
            response_id=response_b,
            format_type="social_post",
            content="tenant b approved",
            word_count=3,
            char_count=17,
            quality_score=0.5,
        )

    with TenantScope("tenant-a"):
        engine = DeploymentEngine()
        formats_a = engine._load_approved_formats(narrative_a, [format_a, format_b], skip_approval=True)

    with TenantScope("tenant-b"):
        engine = DeploymentEngine()
        formats_b = engine._load_approved_formats(narrative_b, [format_a, format_b], skip_approval=True)

    assert len(formats_a) == 1
    assert len(formats_b) == 1
    assert formats_a[0]["content"] == "tenant a approved"
    assert formats_b[0]["content"] == "tenant b approved"


def test_nti_feedback_is_tenant_scoped(monkeypatch):
    database_module = _setup_tenant_db(monkeypatch, "nti_feedback_tenant")

    from app.services.tenant_context import TenantScope
    import app.services.nti_calibration as calibration_module

    calibration_module = importlib.reload(calibration_module)

    with TenantScope("tenant-a"):
        assert calibration_module.record_analyst_feedback(
            narrative_id="shared-narrative",
            override_tier="HIGH",
            reason="tenant a feedback",
            analyst_id="alice",
            original_nti=40.0,
        )
        summary_a = calibration_module.get_feedback_summary()

    with TenantScope("tenant-b"):
        assert calibration_module.record_analyst_feedback(
            narrative_id="shared-narrative",
            override_tier="LOW",
            reason="tenant b feedback",
            analyst_id="bob",
            original_nti=40.0,
        )
        summary_b = calibration_module.get_feedback_summary()

    conn = database_module.get_connection()
    tenants = {
        row[0]
        for row in conn.execute("SELECT tenant_id FROM nti_analyst_feedback").fetchall()
    }

    assert tenants == {"tenant-a", "tenant-b"}
    assert summary_a["total"] == 1
    assert summary_b["total"] == 1


def test_campaign_detection_uses_tenant_scoped_generated_narratives(monkeypatch):
    _setup_tenant_db(monkeypatch, "campaign_detection_tenant")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record
    import app.intelligence.campaign_tracker as campaign_module

    campaign_module = importlib.reload(campaign_module)

    with TenantScope("tenant-a"):
        create_narrative_record(
            label="Coordinated shipping rumor campaign",
            posts=["shipping rumor spreading quickly", "shipping rumor repeated again"],
            actors=["alpha"],
            risk_level="HIGH",
        )
        records_a = campaign_module.load_recent_narrative_records(days_back=30)

    with TenantScope("tenant-b"):
        create_narrative_record(
            label="Local tax confusion narrative",
            posts=["tax confusion in city forum"],
            actors=["beta"],
            risk_level="LOW",
        )
        records_b = campaign_module.load_recent_narrative_records(days_back=30)

    assert len(records_a) == 1
    assert len(records_b) == 1
    assert records_a[0].title == "Coordinated shipping rumor campaign"
    assert records_b[0].title == "Local tax confusion narrative"
    assert "shipping" in records_a[0].fingerprint
    assert "confusion" in records_b[0].fingerprint
