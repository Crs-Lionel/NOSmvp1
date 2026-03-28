import pytest

from app.schemas.events import EventRecord
from app.schemas.runtime import RuntimeConfigModel


def test_event_record_rejects_empty_content():
    with pytest.raises(Exception):
        EventRecord.model_validate(
            {
                "event_id": "1",
                "fingerprint": "abc",
                "platform": "reddit",
                "source": "reddit",
                "content": "",
                "created_at": "2026-03-16T00:00:00+00:00",
                "language": "en",
            }
        )


def test_runtime_config_enforces_https_webhook():
    with pytest.raises(Exception):
        RuntimeConfigModel.model_validate(
            {
                "app_env": "dev",
                "database_backend": "sqlite",
                "queue_backend": "memory",
                "dashboard_host": "localhost",
                "dashboard_username": "admin",
                "dashboard_password": "secret",
                "dashboard_session_ttl_minutes": 10,
                "alert_webhook_url": "http://example.com",
                "request_timeout_seconds": 10,
                "request_retry_attempts": 3,
                "request_retry_backoff_seconds": 1,
                "db_statement_timeout_ms": 1000,
            }
        )
