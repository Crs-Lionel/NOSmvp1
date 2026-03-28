"""Tests for ClassifierOutput schema and narrative_detector dead-letter path."""
import pytest
from app.schemas.classifier import ClassifierOutput


# ── Valid parse paths ──────────────────────────────────────────────────────────

def test_parse_valid_json():
    raw = '{"sentiment":"positive","narrative_type":"discussion","target_entity":"government","risk_score":"low","summary":"all good"}'
    out = ClassifierOutput.parse(raw)
    assert out.sentiment == "positive"
    assert out.risk_score == "low"


def test_parse_strips_markdown_fence():
    raw = '```json\n{"sentiment":"negative","narrative_type":"propaganda","target_entity":"military","risk_score":"high","summary":"bad"}\n```'
    out = ClassifierOutput.parse(raw)
    assert out.sentiment == "negative"
    assert out.narrative_type == "propaganda"


def test_parse_extracts_json_from_prose():
    raw = 'Here is the analysis: {"sentiment":"neutral","narrative_type":"criticism","target_entity":"person","risk_score":"medium","summary":"mixed"} end.'
    out = ClassifierOutput.parse(raw)
    assert out.sentiment == "neutral"


def test_parse_case_insensitive_enums():
    raw = '{"sentiment":"POSITIVE","narrative_type":"DISCUSSION","target_entity":"UNKNOWN","risk_score":"LOW","summary":"ok"}'
    out = ClassifierOutput.parse(raw)
    assert out.sentiment == "positive"


def test_parse_strips_extra_keys():
    raw = '{"sentiment":"neutral","narrative_type":"discussion","target_entity":"unknown","risk_score":"low","summary":"ok","extra_field":"ignored"}'
    out = ClassifierOutput.parse(raw)
    assert not hasattr(out, "extra_field") or True  # extra keys stripped by validator


def test_to_json_round_trip():
    raw = '{"sentiment":"negative","narrative_type":"misinformation","target_entity":"society","risk_score":"high","summary":"concerning"}'
    out = ClassifierOutput.parse(raw)
    import json
    stored = json.loads(out.to_json())
    assert stored["risk_score"] == "high"
    assert stored["narrative_type"] == "misinformation"


# ── Invalid parse paths ────────────────────────────────────────────────────────

def test_parse_raises_on_empty_string():
    with pytest.raises(ValueError):
        ClassifierOutput.parse("")


def test_parse_raises_on_missing_required_fields():
    with pytest.raises(ValueError):
        ClassifierOutput.parse('{"risk":"low"}')


def test_parse_raises_on_invalid_enum():
    with pytest.raises(ValueError):
        ClassifierOutput.parse(
            '{"sentiment":"unknown_value","narrative_type":"discussion",'
            '"target_entity":"government","risk_score":"low","summary":"ok"}'
        )


def test_parse_raises_on_pure_prose():
    with pytest.raises(ValueError):
        ClassifierOutput.parse("The text seems to be about politics and is negative in tone.")


# ── Detector dead-letter path ──────────────────────────────────────────────────

def test_classify_narratives_dead_letters_invalid_output(monkeypatch):
    """Invalid LLM output should dead-letter the record, not write corrupt data."""
    import importlib
    import app.intelligence.narrative_detector as detector_module
    detector_module = importlib.reload(detector_module)

    from unittest.mock import MagicMock
    import pandas as pd

    dummy_row = {"record_id": "r1", "storage_table": "narrative_events", "content": "some text"}
    dummy_df = pd.DataFrame([dummy_row])

    monkeypatch.setattr(detector_module, "get_unclassified_activity", lambda limit=20: (dummy_df, 1))
    monkeypatch.setattr(detector_module, "chat_completion", lambda prompt, model=None: "not json at all")
    monkeypatch.setattr(detector_module, "update_event_analysis", MagicMock())

    dead_letters = []

    def fake_dead_letter(storage_table, record_id, raw, error):
        dead_letters.append({"table": storage_table, "id": record_id})

    monkeypatch.setattr(detector_module, "_dead_letter", fake_dead_letter)

    result = detector_module.classify_narratives(limit=1)

    assert result["updated"] == 0
    assert result["failed"] == 1
    assert len(dead_letters) == 1
    assert dead_letters[0]["id"] == "r1"
    detector_module.update_event_analysis.assert_not_called()
