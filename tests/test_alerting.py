import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_alert_summary_reports_failure_threshold(monkeypatch):
    base_dir = Path("tests_artifacts") / f"alerting_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("ALERT_FAILED_RUNS_THRESHOLD", "1")
    monkeypatch.setenv("ALERT_UNCLASSIFIED_THRESHOLD", "999999")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()

    import app.storage.run_history_repository as run_history_module
    run_history_module = importlib.reload(run_history_module)

    now = datetime.now(timezone.utc)
    run_history_module.record_collector_run("rss", "failed", now, now, "boom")

    import app.services.alerting as alerting_module
    alerting_module = importlib.reload(alerting_module)

    summary = alerting_module.get_alert_summary()

    assert len(summary["alerts"]) >= 1


def test_alert_summary_reports_degraded_workers_and_semantic_drift(monkeypatch):
    base_dir = Path("tests_artifacts") / f"alerting_drift_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("SEMANTIC_DRIFT_NEUTRAL_PCT_CEILING", "0.8")
    monkeypatch.setenv("SEMANTIC_DRIFT_LOW_RISK_PCT_CEILING", "0.8")

    from app.config import settings as settings_module
    import app.services.alerting as alerting_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)
    alerting_module = importlib.reload(alerting_module)

    monkeypatch.setattr(
        alerting_module,
        "get_worker_state_summary",
        lambda: {"workers": 2, "healthy_workers": 1, "degraded_workers": 1, "active_leases": 1},
    )
    monkeypatch.setattr(alerting_module, "get_system_metrics", lambda: {"unclassified_rows": 0})
    monkeypatch.setattr(alerting_module, "get_run_summary", lambda hours=24: {"failed_runs": 0})
    monkeypatch.setattr(alerting_module, "get_recent_failures", lambda limit=5: [])
    monkeypatch.setattr(alerting_module, "get_dead_letter_count", lambda: 0)
    monkeypatch.setattr(
        alerting_module,
        "_get_classifier_drift_summary",
        lambda: {"total": 10, "pct_neutral": 0.95, "pct_low_risk": 0.91},
    )

    summary = alerting_module.get_alert_summary()
    messages = [alert["message"] for alert in summary["alerts"]]

    assert any("degraded state" in message for message in messages)
    assert any("neutral rate" in message for message in messages)
    assert any("low-risk rate" in message for message in messages)
