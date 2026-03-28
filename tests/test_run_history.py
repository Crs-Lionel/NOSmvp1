import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_run_history_records_and_reports_runs(monkeypatch):
    base_dir = Path("tests_artifacts") / f"run_history_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()

    import app.storage.run_history_repository as run_history_module
    run_history_module = importlib.reload(run_history_module)

    now = datetime.now(timezone.utc)
    run_history_module.record_collector_run("rss", "success", now, now)
    run_history_module.record_collector_run("reddit", "failed", now, now, "boom")

    summary = run_history_module.get_run_summary(hours=24)
    failures = run_history_module.get_recent_failures(limit=5)
    runs = run_history_module.get_recent_collector_runs(limit=5)

    assert summary["total_runs"] == 2
    assert summary["failed_runs"] == 1
    assert len(failures) == 1
    assert len(runs) == 2
