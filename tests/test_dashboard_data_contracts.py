import importlib
from pathlib import Path
from uuid import uuid4


def test_dashboard_repositories_return_frames(monkeypatch):
    base_dir = Path("tests_artifacts") / f"dashboard_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("QUEUE_BACKEND", "memory")

    from app.config import settings as settings_module
    import app.storage.database as database_module
    import app.storage.narrative_repository as repository_module
    import app.storage.run_history_repository as run_history_module

    settings_module.get_settings.cache_clear()
    database_module = importlib.reload(database_module)
    repository_module = importlib.reload(repository_module)
    run_history_module = importlib.reload(run_history_module)
    database_module.init_db()

    df, total = repository_module.get_activity_frame(limit=10)
    runs, run_total = run_history_module.get_recent_collector_runs(limit=10)

    assert hasattr(df, "empty")
    assert total >= 0
    assert hasattr(runs, "empty")
    assert run_total >= 0
