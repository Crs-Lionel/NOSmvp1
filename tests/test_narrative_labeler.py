"""Tests for narrative_labeler.py — parse_label and context injection."""

import json
import pytest
from unittest.mock import patch

from app.intelligence.narrative_labeler import parse_label


def test_parse_label_clean_json():
    raw = json.dumps({
        "narrative_title": "Test narrative",
        "risk_level": "HIGH",
        "sentiment": "negative",
    })
    result = parse_label(raw)
    assert result["narrative_title"] == "Test narrative"
    assert result["risk_level"] == "HIGH"


def test_parse_label_with_markdown_fences():
    raw = "```json\n{\"narrative_title\": \"Test\", \"risk_level\": \"MEDIUM\"}\n```"
    result = parse_label(raw)
    assert result["risk_level"] == "MEDIUM"


def test_parse_label_embedded_json():
    raw = "Some preamble text\n{\"narrative_title\": \"Test\", \"risk_level\": \"LOW\"}\nTrailing"
    result = parse_label(raw)
    assert result["risk_level"] == "LOW"


def test_parse_label_fallback_on_garbage():
    result = parse_label("this is not json at all")
    assert "narrative_title" in result
    assert result["risk_level"] == "LOW"


def test_parse_label_empty():
    result = parse_label("")
    assert result["risk_level"] == "LOW"


def test_parse_label_preserves_all_fields():
    data = {
        "narrative_title": "Disinformation campaign",
        "narrative_description": "Coordinated effort to undermine trust.",
        "sentiment": "negative",
        "risk_level": "CRITICAL",
        "risk_factors": ["CIB detected", "anti-pluralist actor"],
        "coordinated": True,
        "political_actors": ["Party X"],
        "recommended_action": "escalate",
    }
    result = parse_label(json.dumps(data))
    assert result["coordinated"] is True
    assert result["recommended_action"] == "escalate"
    assert "CIB detected" in result["risk_factors"]


@patch("app.intelligence.narrative_labeler.chat_completion", return_value=json.dumps({
    "narrative_title": "Mock narrative",
    "risk_level": "MEDIUM",
    "sentiment": "neutral",
    "risk_factors": [],
    "coordinated": False,
    "political_actors": [],
    "recommended_action": "monitor",
}))
@patch("app.intelligence.narrative_labeler._get_political_context", return_value="")
@patch("app.intelligence.narrative_labeler._get_cib_context", return_value="")
@patch("app.intelligence.narrative_labeler._get_reliability_context", return_value="")
def test_label_cluster_returns_json_string(mock_rel, mock_cib, mock_pol, mock_llm):
    from app.intelligence.narrative_labeler import label_cluster
    result = label_cluster(["Post one", "Post two"])
    parsed = json.loads(result)
    assert parsed["risk_level"] == "MEDIUM"


def test_label_cluster_empty_texts():
    from app.intelligence.narrative_labeler import label_cluster
    result = label_cluster([])
    parsed = json.loads(result)
    assert "narrative_title" in parsed
