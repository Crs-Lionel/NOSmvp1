import importlib.util
from pathlib import Path

import pytest


def _load_script_module():
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "drain_unclassified.py"
    spec = importlib.util.spec_from_file_location("drain_unclassified_script", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_drain_accumulates_batch_results(monkeypatch):
    module = _load_script_module()

    counts = iter([(None, 100), (None, 60)])
    calls = []

    monkeypatch.setattr(module, "get_unclassified_activity", lambda limit=1: next(counts))

    def fake_classify_narratives(*, limit, model, max_runtime_seconds):
        calls.append(
            {
                "limit": limit,
                "model": model,
                "max_runtime_seconds": max_runtime_seconds,
            }
        )
        return {"processed": 20, "updated": 20, "failed": 0}

    monkeypatch.setattr(module, "classify_narratives", fake_classify_narratives)

    result = module.drain(
        batch_runs=2,
        batch_limit=20,
        model="test-model",
    )

    assert result["before_unclassified"] == 100
    assert result["after_unclassified"] == 60
    assert result["processed_estimate"] == 40
    assert result["processed"] == 40
    assert result["updated"] == 40
    assert result["failed"] == 0
    assert result["batch_runs_completed"] == 2
    assert calls == [
        {"limit": 20, "model": "test-model", "max_runtime_seconds": None},
        {"limit": 20, "model": "test-model", "max_runtime_seconds": None},
    ]


def test_drain_stops_when_time_budget_is_exhausted(monkeypatch):
    module = _load_script_module()

    counts = iter([(None, 50), (None, 30)])
    time_values = iter([0.0, 0.2, 0.9, 1.1])
    calls = []

    monkeypatch.setattr(module, "get_unclassified_activity", lambda limit=1: next(counts))
    monkeypatch.setattr(module.time, "monotonic", lambda: next(time_values))

    def fake_classify_narratives(*, limit, model, max_runtime_seconds):
        calls.append(max_runtime_seconds)
        return {"processed": 10, "updated": 10, "failed": 0}

    monkeypatch.setattr(module, "classify_narratives", fake_classify_narratives)

    result = module.drain(
        batch_runs=3,
        batch_limit=10,
        max_runtime_seconds=1.0,
        model="budget-model",
    )

    assert result["batch_runs_completed"] == 2
    assert result["processed"] == 20
    assert result["updated"] == 20
    assert result["failed"] == 0
    assert result["processed_estimate"] == 20
    assert calls == [pytest.approx(0.8), pytest.approx(0.1)]
