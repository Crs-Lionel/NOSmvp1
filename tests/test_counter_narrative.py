"""Tests for counter_narrative.py — platform targeting."""

import pytest
from unittest.mock import patch
import json


@patch("app.response.counter_narrative.chat_completion", return_value="Test counter-narrative response")
def test_generates_response(mock_llm):
    from app.response.counter_narrative import generate_response
    result = generate_response("Test label", ["Post 1", "Post 2"])
    assert result == "Test counter-narrative response"
    assert mock_llm.called


@patch("app.response.counter_narrative.chat_completion", return_value="Tweet response")
def test_twitter_platform_in_prompt(mock_llm):
    from app.response.counter_narrative import generate_response
    generate_response("Label", ["Post"], platform="twitter")
    prompt = mock_llm.call_args_list[0][0][0]
    assert "280 characters" in prompt or "Twitter" in prompt


@patch("app.response.counter_narrative.chat_completion", return_value="Reddit response")
def test_reddit_platform_in_prompt(mock_llm):
    from app.response.counter_narrative import generate_response
    generate_response("Label", ["Post"], platform="reddit")
    prompt = mock_llm.call_args_list[0][0][0]
    assert "Reddit" in prompt or "evidence-based" in prompt


def test_ignore_action_skips_llm():
    from app.response.counter_narrative import generate_response
    label = json.dumps({"narrative_title": "Low risk", "risk_level": "LOW", "recommended_action": "ignore"})
    result = generate_response(label, ["Post"])
    assert "No counter-narrative required" in result


@patch("app.response.counter_narrative.chat_completion", side_effect=Exception("LLM down"))
def test_graceful_failure(mock_llm):
    from app.response.counter_narrative import generate_response
    result = generate_response("Label", ["Post"])
    assert "failed" in result.lower() or "unavailable" in result.lower()


@patch("app.response.counter_narrative.chat_completion", return_value="Default response")
def test_unknown_platform_uses_default(mock_llm):
    from app.response.counter_narrative import generate_response
    result = generate_response("Label", ["Post"], platform="myspace")
    assert result == "Default response"
