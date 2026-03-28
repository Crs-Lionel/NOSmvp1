"""Tests for dead-letter alert threshold in alerting.py."""
import importlib
from pathlib import Path
from uuid import uuid4


def _setup(monkeypatch, name: str):
    base_dir = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    # Re-bind imports that may be stale after other tests reload app.storage.database
    import app.storage.dead_letter_repository as _dlr
    importlib.reload(_dlr)
    import app.services.alerting as _alerting
    importlib.reload(_alerting)


def test_no_dead_letter_alert_below_threshold(monkeypatch):
    _setup(monkeypatch, "dl_alert_below")
    monkeypatch.setenv("ALERT_DEAD_LETTER_THRESHOLD", "10")

    from app.config import settings as settings_module
    from app.storage import database as db_module

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    from app.services.alerting import get_alert_summary

    summary = get_alert_summary()
    dead_letter_alerts = [a for a in summary["alerts"] if "dead-letter" in a["message"]]
    assert len(dead_letter_alerts) == 0


def test_dead_letter_alert_fires_at_threshold(monkeypatch):
    _setup(monkeypatch, "dl_alert_at")
    monkeypatch.setenv("ALERT_DEAD_LETTER_THRESHOLD", "2")

    from app.config import settings as settings_module
    from app.storage import database as db_module
    from app.storage.dead_letter_repository import record_dead_letter

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    record_dead_letter("raw", {"x": 1}, "boom", "clean_worker")
    record_dead_letter("raw", {"x": 2}, "boom", "clean_worker")

    from app.services.alerting import get_alert_summary

    summary = get_alert_summary()
    dead_letter_alerts = [a for a in summary["alerts"] if "dead-letter" in a["message"]]
    assert len(dead_letter_alerts) == 1
    assert dead_letter_alerts[0]["severity"] == "warning"


def test_dead_letter_alert_threshold_configurable(monkeypatch):
    """Threshold=1 means a single dead letter fires the alert."""
    _setup(monkeypatch, "dl_alert_one")
    monkeypatch.setenv("ALERT_DEAD_LETTER_THRESHOLD", "1")

    from app.config import settings as settings_module
    from app.storage import database as db_module
    from app.storage.dead_letter_repository import record_dead_letter

    settings_module.get_settings.cache_clear()
    db_module.conn = None
    db_module._conn_signature = None
    db_module.init_db()

    record_dead_letter("raw", {}, "error", "test_stage")

    from app.services.alerting import get_alert_summary

    summary = get_alert_summary()
    dead_letter_alerts = [a for a in summary["alerts"] if "dead-letter" in a["message"]]
    assert len(dead_letter_alerts) == 1
