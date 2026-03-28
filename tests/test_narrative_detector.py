import importlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def test_classify_narratives_updates_event_analysis(monkeypatch):
    base_dir = Path("tests_artifacts") / f"detector_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()
    database_module.insert_event(
        {
            "event_id": "evt-detector",
            "fingerprint": "fp-detector",
            "platform": "rss",
            "source": "Feed",
            "community": "news",
            "author": "author",
            "title": "Title",
            "content": "India discussion",
            "url": "https://example.com",
            "created_at": datetime.now(timezone.utc),
            "language": "en",
            "metadata": {},
        }
    )

    import app.storage.narrative_repository as repository_module
    repository_module = importlib.reload(repository_module)

    import app.intelligence.narrative_detector as detector_module
    detector_module = importlib.reload(detector_module)

    VALID_OUTPUT = (
        '{"sentiment":"neutral","narrative_type":"discussion",'
        '"target_entity":"government","risk_score":"low","summary":"test"}'
    )
    calls = []
    monkeypatch.setattr(detector_module, "chat_completion", lambda prompt, model=None: calls.append(model) or VALID_OUTPUT)

    result = detector_module.classify_narratives(limit=10, model="test-model")

    row = database_module.cursor.execute(
        "SELECT analysis FROM narrative_events WHERE event_id = ?",
        ("evt-detector",)
    ).fetchone()

    import json
    stored = json.loads(row[0])
    assert stored["sentiment"] == "neutral"
    assert stored["risk_score"] == "low"
    assert result["updated"] == 1
    assert calls == ["test-model"]


def test_classify_narratives_respects_time_budget(monkeypatch):
    import app.intelligence.narrative_detector as detector_module
    detector_module = importlib.reload(detector_module)

    class DummyRows:
        def __len__(self):
            return 3

        def iterrows(self):
            yield 0, {"record_id": "a", "storage_table": "narrative_events", "content": "x"}
            yield 1, {"record_id": "b", "storage_table": "narrative_events", "content": "y"}
            yield 2, {"record_id": "c", "storage_table": "narrative_events", "content": "z"}

    VALID_OUTPUT = (
        '{"sentiment":"negative","narrative_type":"hostility",'
        '"target_entity":"government","risk_score":"high","summary":"test"}'
    )
    monkeypatch.setattr(detector_module, "get_unclassified_activity", lambda limit=20: (DummyRows(), 3))
    monkeypatch.setattr(detector_module, "chat_completion", lambda prompt, model=None: VALID_OUTPUT)
    monkeypatch.setattr(detector_module, "update_event_analysis", lambda event_id, analysis: None)

    ticks = iter([0.0, 0.0, 0.6, 1.2])
    monkeypatch.setattr(detector_module.time, "monotonic", lambda: next(ticks))

    result = detector_module.classify_narratives(limit=3, max_runtime_seconds=1.0)

    assert result["processed"] == 2
    assert result["updated"] == 2
