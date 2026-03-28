import importlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_monitoring_snapshot_and_prometheus_export(monkeypatch):
    base_dir = Path("tests_artifacts") / f"monitoring_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("MONITORING_OUTPUT_PATH", str(base_dir / "logs" / "metrics.json"))
    monkeypatch.setenv("ALERT_OUTPUT_PATH", str(base_dir / "logs" / "alerts.jsonl"))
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

    import app.services.monitoring as monitoring_module

    monitoring_module = importlib.reload(monitoring_module)

    snapshot_path = monitoring_module.write_monitoring_snapshot()
    summary = monitoring_module.publish_alerts()
    snapshot = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    prometheus = monitoring_module.render_prometheus_metrics(snapshot)

    assert Path(snapshot_path).exists()
    assert "metrics" in snapshot
    assert summary["delivered"] >= 1
    assert "narrative_activity_rows" in prometheus
    assert "narrative_embedding_semantic_active" in prometheus
    assert "narrative_cib_detection_active" in prometheus
    assert "narrative_llm_tokens_total" in prometheus
