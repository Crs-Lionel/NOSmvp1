import os
import sys
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

# allow imports from project root
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import get_settings, validate_runtime_config
from app.services.alerting import get_alert_summary
from app.services.auth import get_masked_runtime_profile, require_local_runtime_for_sensitive_mode
from app.services.collector_loader import load_collector
from app.services.logger import get_logger
from app.services.monitoring import build_monitoring_snapshot
from app.services.source_registry import get_sources
from app.storage.database import get_connection, init_db
from app.storage.metrics_repository import get_system_metrics
from app.storage.run_history_repository import get_recent_failures, get_run_summary


logger = get_logger("health_check")


def _json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    if isinstance(value, Path):
        return str(value)
    return str(value)


def run_health_check():
    settings = validate_runtime_config(
        require_openrouter=False,
        require_dashboard_credentials=False,
    )
    require_local_runtime_for_sensitive_mode()
    init_db()

    results = {
        "config": {
            "database_path": str(settings.database_path),
            "log_dir": str(settings.log_dir),
            "openrouter_configured": bool(settings.openrouter_api_key),
            "hf_token_configured": bool(settings.hf_token),
        },
        "runtime_profile": get_masked_runtime_profile(),
        "database": {"ok": False},
        "collectors": {},
        "embedding_model": {"ok": False},
        "metrics": {},
        "collector_runs": {},
        "recent_failures": [],
        "alerts": [],
        "monitoring_snapshot_path": "",
    }

    try:
        conn = get_connection()
        conn.execute("SELECT 1")
        conn.close()
        results["database"]["ok"] = True
    except Exception as exc:
        results["database"]["error"] = str(exc)

    for source in get_sources():
        name = source["name"]
        results["collectors"][name] = {"loadable": load_collector(name) is not None}

    try:
        results["metrics"] = get_system_metrics()
    except Exception as exc:
        results["metrics"] = {"error": str(exc)}

    try:
        results["collector_runs"] = get_run_summary(hours=24)
        failures_df = get_recent_failures(limit=5)
        results["recent_failures"] = failures_df.to_dict(orient="records")
    except Exception as exc:
        results["collector_runs"] = {"error": str(exc)}

    try:
        results["alerts"] = get_alert_summary()["alerts"]
    except Exception as exc:
        results["alerts"] = [{"severity": "error", "message": str(exc)}]

    try:
        monitoring_snapshot = build_monitoring_snapshot()
        results["monitoring_snapshot_path"] = monitoring_snapshot["monitoring_output_path"]
    except Exception as exc:
        results["monitoring_snapshot_path"] = str(exc)

    try:
        from app.services.embedding_service import embed_text

        vector = embed_text("health check")
        results["embedding_model"]["ok"] = bool(vector)
        results["embedding_model"]["vector_size"] = len(vector)
    except Exception as exc:
        results["embedding_model"]["error"] = str(exc)

    logger.info("Health check complete")
    print(json.dumps(results, indent=2, default=_json_default))


if __name__ == "__main__":
    run_health_check()
