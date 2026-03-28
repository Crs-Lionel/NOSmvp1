import importlib
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.deployment.channels.base import ChannelAdapter, PublishResult


def _setup_deployment_db(monkeypatch, name: str):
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


class _SequenceChannel(ChannelAdapter):
    channel_id = "test-channel"
    channel_name = "Test Channel"

    def __init__(self, responses):
        self._responses = list(responses)
        self.publish_calls = 0

    def can_publish(self) -> bool:
        return True

    def publish(self, content: str, format_type: str, narrative_id: int, metadata=None) -> PublishResult:
        self.publish_calls += 1
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def test_deploy_with_retry_respects_retry_after_metadata(monkeypatch):
    from app.deployment.deployment_engine import DeploymentEngine

    channel = _SequenceChannel(
        [
            PublishResult(
                success=False,
                channel="test-channel",
                error_message="429 rate limit",
                metadata={"retry_after_seconds": 12},
            ),
            PublishResult(success=True, channel="test-channel", post_url="https://example.test/post/1"),
        ]
    )
    sleeps = []
    monkeypatch.setattr("app.deployment.deployment_engine.time.sleep", sleeps.append)

    engine = DeploymentEngine()
    result = engine._deploy_with_retry(
        channel=channel,
        content="payload",
        format_type="social_post",
        narrative_id=1,
        idempotency_key="abc123",
    )

    assert result.success is True
    assert result.attempts == 2
    assert result.idempotency_key == "abc123"
    assert sleeps == [12]


def test_deploy_skips_duplicate_sent_publish(monkeypatch):
    database_module = _setup_deployment_db(monkeypatch, "deployment_idempotency")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.response.content_generator as content_module
    from app.deployment.deployment_engine import DeploymentEngine

    content_module = importlib.reload(content_module)

    with TenantScope("tenant-a"):
        narrative_id = create_narrative_record(label="Narrative", posts=["a"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp a")
        format_id = content_module._persist_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="social_post",
            content="tenant a approved",
            word_count=3,
            char_count=17,
            quality_score=0.9,
        )
        conn = database_module.get_connection()
        key = DeploymentEngine._compute_idempotency_key(narrative_id, format_id, "test-channel")
        conn.execute(
            """
            INSERT INTO response_deployments
            (narrative_id, response_id, channel, deployment_status, post_url, error_message,
             retry_count, deployed_at, created_at, tenant_id, idempotency_key)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                narrative_id,
                response_id,
                "test-channel",
                "sent",
                "https://example.test/already-sent",
                None,
                0,
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
                "tenant-a",
                key,
            ),
        )
        conn.commit()

        channel = _SequenceChannel([PublishResult(success=True, channel="test-channel")])
        engine = DeploymentEngine()
        engine._channels = [channel]
        summary = engine.deploy(narrative_id=narrative_id, format_ids=[format_id], skip_approval_check=True)

    assert channel.publish_calls == 0
    assert summary.successful_channels == ["test-channel"]
    assert summary.results[0].metadata["idempotent_replay"] is True
    assert summary.results[0].post_url == "https://example.test/already-sent"


def test_record_deployment_persists_idempotency_key(monkeypatch):
    database_module = _setup_deployment_db(monkeypatch, "deployment_audit_key")

    from app.services.tenant_context import TenantScope
    from app.deployment.deployment_engine import ChannelDeployResult, DeploymentEngine

    with TenantScope("tenant-a"):
        engine = DeploymentEngine()
        engine._record_deployment(
            narrative_id=1,
            response_id=2,
            channel="test-channel",
            result=ChannelDeployResult(
                channel="test-channel",
                format_type="social_post",
                success=True,
                post_url="https://example.test/post/1",
                attempts=2,
                idempotency_key="key-123",
            ),
        )
        row = database_module.get_connection().execute(
            "SELECT idempotency_key, retry_count FROM response_deployments WHERE tenant_id = ?",
            ("tenant-a",),
        ).fetchone()

    assert row["idempotency_key"] == "key-123"
    assert row["retry_count"] == 1


def test_record_deployment_persists_delivery_proof(monkeypatch):
    database_module = _setup_deployment_db(monkeypatch, "deployment_proof")

    from app.services.tenant_context import TenantScope
    from app.deployment.deployment_engine import ChannelDeployResult, DeploymentEngine

    with TenantScope("tenant-a"):
        engine = DeploymentEngine()
        engine._record_deployment(
            narrative_id=7,
            response_id=8,
            channel="test-channel",
            result=ChannelDeployResult(
                channel="test-channel",
                format_type="social_post",
                success=True,
                post_url="https://example.test/post/7",
                attempts=1,
                idempotency_key="proof-123",
                metadata={"reach_estimate": 1200, "message_id": "abc"},
            ),
        )
        row = database_module.get_connection().execute(
            "SELECT delivery_proof_json, reach_estimate FROM response_deployments WHERE tenant_id = ?",
            ("tenant-a",),
        ).fetchone()

    assert '"message_id": "abc"' in row["delivery_proof_json"]
    assert row["reach_estimate"] == 1200


def test_preflight_reports_ready_formats_and_channels(monkeypatch):
    _setup_deployment_db(monkeypatch, "deployment_preflight")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.response.content_generator as content_module
    from app.deployment.deployment_engine import DeploymentEngine

    content_module = importlib.reload(content_module)

    with TenantScope("tenant-a"):
        narrative_id = create_narrative_record(label="Narrative", posts=["a"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp a")
        format_id = content_module._persist_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="social_post",
            content="tenant a approved",
            word_count=3,
            char_count=17,
            quality_score=0.9,
        )
        conn = importlib.import_module("app.storage.database").get_connection()
        conn.execute(
            "UPDATE generated_responses SET approved_by=? WHERE id=?",
            ("analyst-a", response_id),
        )
        conn.execute(
            "UPDATE content_formats SET approval_status='APPROVED' WHERE id=?",
            (format_id,),
        )
        conn.commit()
        engine = DeploymentEngine()
        preflight = engine.preflight(narrative_id=narrative_id, skip_approval_check=True)

    assert preflight["ready"] is True
    assert preflight["formats_ready"] == 1
    assert format_id in preflight["format_ids"]
    assert "logfile" in preflight["ready_channels"]
    assert preflight["channel_fit"]
    assert preflight["channel_fit"][0]["format_type"] == "social_post"


def test_preflight_reports_policy_block_when_approver_missing(monkeypatch):
    _setup_deployment_db(monkeypatch, "deployment_policy_block")

    from app.services.tenant_context import TenantScope
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    import app.response.content_generator as content_module
    from app.deployment.deployment_engine import DeploymentEngine

    content_module = importlib.reload(content_module)

    with TenantScope("tenant-a"):
        narrative_id = create_narrative_record(label="Narrative", posts=["a"], risk_level="HIGH")
        response_id = create_response_record(narrative_id=narrative_id, response_text="resp a")
        content_module._persist_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type="social_post",
            content="tenant a approved",
            word_count=3,
            char_count=17,
            quality_score=0.9,
        )
        conn = importlib.import_module("app.storage.database").get_connection()
        conn.execute(
            "UPDATE content_formats SET approval_status='APPROVED' WHERE response_id = ?",
            (response_id,),
        )
        conn.commit()
        engine = DeploymentEngine()
        preflight = engine.preflight(narrative_id=narrative_id)

    assert preflight["ready"] is False
    assert preflight["policy_checks"]
    assert preflight["policy_checks"][0]["allow"] is False


def test_twitter_channel_captures_retry_after(monkeypatch):
    import app.deployment.channels.twitter as twitter_module

    monkeypatch.setenv("TWITTER_API_KEY", "key")
    monkeypatch.setenv("TWITTER_API_SECRET", "secret")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN", "token")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN_SECRET", "access")
    twitter_module = importlib.reload(twitter_module)

    class TooManyRequests(Exception):
        def __init__(self):
            self.response = types.SimpleNamespace(headers={"Retry-After": "15"})
            super().__init__("429 Too Many Requests")

    class FakeClient:
        def create_tweet(self, **kwargs):
            raise TooManyRequests()

    fake_tweepy = types.SimpleNamespace(Client=lambda **kwargs: FakeClient())
    monkeypatch.setitem(sys.modules, "tweepy", fake_tweepy)

    channel = twitter_module.TwitterChannel()
    result = channel.publish(content="hello", format_type="social_post", narrative_id=42)

    assert result.success is False
    assert result.metadata["retry_after_seconds"] == 15.0
