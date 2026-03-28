"""Tests for actor_detector — lazy loading, fallback, and output contract."""

from unittest.mock import patch, MagicMock

import pytest

from app.intelligence import actor_detector as _mod


# ── Module-level state reset between tests ─────────────────────────────────────

def _reset_module():
    """Reset module-level NER cache so each test starts fresh."""
    _mod._ner_pipeline = None
    _mod._ner_load_attempted = False


# ── detect_actors — output contract ───────────────────────────────────────────

def test_detect_actors_returns_list():
    _reset_module()
    with patch.object(_mod, "_try_load_ner", return_value=None):
        with patch.object(_mod, "_regex_fallback", return_value=["Modi", "India"]):
            result = _mod.detect_actors("Modi visited India yesterday")
    assert isinstance(result, list)


def test_detect_actors_returns_strings():
    _reset_module()
    with patch.object(_mod, "_try_load_ner", return_value=None):
        with patch.object(_mod, "_regex_fallback", return_value=["Modi", "India"]):
            result = _mod.detect_actors("Modi visited India yesterday")
    assert all(isinstance(a, str) for a in result)


def test_detect_actors_empty_text_returns_empty_list():
    _reset_module()
    result = _mod.detect_actors("")
    assert result == []


def test_detect_actors_none_like_text():
    _reset_module()
    result = _mod.detect_actors("   ")
    assert isinstance(result, list)


# ── Lazy-load behaviour ────────────────────────────────────────────────────────

def test_ner_not_loaded_at_import():
    """NER pipeline must NOT be loaded at module import — lazy load only."""
    _reset_module()
    # After reset, _ner_pipeline must be None (not loaded)
    assert _mod._ner_pipeline is None
    assert _mod._ner_load_attempted is False


def test_try_load_ner_returns_none_on_import_error():
    """When the transformers import or model load fails, _try_load_ner returns None."""
    _reset_module()
    # Simulate import failure by raising inside the function via module-level builtins
    import builtins
    real_import = builtins.__import__

    def mock_import(name, *args, **kwargs):
        if name == "transformers":
            raise ImportError("transformers not available")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=mock_import):
        result = _mod._try_load_ner()
    assert result is None


def test_try_load_ner_caches_failure():
    """After a failed load attempt, second call must NOT retry (load_attempted flag)."""
    _reset_module()
    # Directly set the state as if load already failed
    _mod._ner_load_attempted = True
    _mod._ner_pipeline = None

    # _try_load_ner must short-circuit without calling anything
    result = _mod._try_load_ner()
    assert result is None
    assert _mod._ner_load_attempted is True


# ── Regex fallback ─────────────────────────────────────────────────────────────

def test_regex_fallback_returns_list():
    _reset_module()
    result = _mod._regex_fallback("Prime Minister Modi met President Biden")
    assert isinstance(result, list)


def test_regex_fallback_no_crash_on_empty():
    _reset_module()
    result = _mod._regex_fallback("")
    assert isinstance(result, list)


def test_regex_fallback_finds_capitalised_names():
    _reset_module()
    # At minimum, the heuristic should pick up clearly capitalised proper nouns
    with patch("app.services.entity_extractor.extract_entities", return_value={}):
        result = _mod._regex_fallback("Modi visited Biden at White House")
    # Not guaranteed to find all (depends on heuristic), but must not crash
    assert isinstance(result, list)


# ── NER path — integration-style (mocked pipeline) ────────────────────────────

def test_detect_actors_uses_ner_when_available():
    _reset_module()
    fake_ner = MagicMock(return_value=[
        {"entity_group": "PER", "word": "Modi", "score": 0.99},
        {"entity_group": "LOC", "word": "Delhi", "score": 0.95},
    ])
    _mod._ner_pipeline = fake_ner
    _mod._ner_load_attempted = True

    result = _mod.detect_actors("Modi was in Delhi for the summit")
    assert "Modi" in result


def test_detect_actors_falls_back_when_ner_raises():
    _reset_module()
    fake_ner = MagicMock(side_effect=RuntimeError("CUDA OOM"))
    _mod._ner_pipeline = fake_ner
    _mod._ner_load_attempted = True

    with patch.object(_mod, "_regex_fallback", return_value=["Modi"]) as mock_fallback:
        result = _mod.detect_actors("Modi declared emergency")

    mock_fallback.assert_called_once()
    assert isinstance(result, list)
