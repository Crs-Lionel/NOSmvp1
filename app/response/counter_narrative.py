"""Counter-narrative generator with platform targeting + quality scoring + multi-variant.

Features:
  1. Platform targeting: Twitter / Reddit / default tone calibration
  2. Quality scoring: each response scored on factual_tone, conciseness, actionability
  3. Multi-variant: generates 2 candidates, returns highest-scoring one
  4. Ignore gate: skips LLM call for narratives marked recommended_action=ignore

Platform instructions:
  twitter   — ≤280 chars, punchy, 1-2 hashtags
  reddit    — 3-5 sentences, balanced, cite-able
  default   — authoritative, general social media
"""

import json
import re
from typing import Optional

from app.config.llm_config import MODEL
from app.services.llm_service import (
    LLMUnavailableError,
    chat_completion,
    sanitize_untrusted_text,
    wrap_untrusted_content,
)
from app.services.logger import get_logger

logger = get_logger("counter_narrative")

_PLATFORM_INSTRUCTIONS = {
    "twitter": (
        "Write a Twitter/X response. "
        "STRICT limit: 280 characters. "
        "Include 1-2 relevant hashtags. "
        "Tone: confident, factual, direct. Single tweet only."
    ),
    "reddit": (
        "Write a Reddit comment. "
        "Length: 3-5 sentences. "
        "Tone: calm, evidence-based, cite-able. "
        "Acknowledge the opposing perspective before countering."
    ),
    "default": (
        "Write a social media response for general platforms. "
        "Length: 2-4 sentences. Tone: factual, non-aggressive, authoritative."
    ),
}

_SCORE_PROMPT = """Rate this counter-narrative response on three dimensions (1-10 each):
  factual_tone: Is it factual and credible, not propagandistic?
  conciseness: Is it tight and to-the-point?
  actionability: Does it give the reader something clear to think or do?

Response to evaluate:
{response}

Return ONLY JSON: {{"factual_tone": N, "conciseness": N, "actionability": N}}"""


def _score_response(response_text: str) -> float:
    """Score a response 0-1 using LLM evaluation. Returns 0.5 on any failure."""
    try:
        raw = chat_completion(
            _SCORE_PROMPT.format(response=wrap_untrusted_content(response_text[:500])),
            model=MODEL,
        )
        cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
        scores = json.loads(cleaned)
        total = sum(float(scores.get(k, 5)) for k in ("factual_tone", "conciseness", "actionability"))
        return round(total / 30.0, 4)   # normalise to 0-1
    except Exception:
        return 0.5


def _build_prompt(
    label_summary: str,
    risk: str,
    recommended_action: str,
    sample: str,
    platform_instruction: str,
) -> str:
    return f"""You are a strategic communications expert protecting India's national interest.

A narrative is circulating online:
{label_summary}

Risk level: {risk}
Recommended action: {recommended_action}

Example posts:
{sample}

TASK: {platform_instruction}

Requirements:
- Factual and verifiable — no unsupported claims
- Pro-India but credible — not propagandistic
- If risk is CRITICAL or HIGH, be assertive; if LOW or MEDIUM, be informational

Return only the response text. No preamble."""


def generate_response(
    narrative_label: str,
    narrative_posts: list,
    platform: str = "default",
    multi_variant: bool = True,
) -> str:
    """Generate a platform-targeted counter-narrative response.

    Args:
        narrative_label:  LLM label string (may be JSON).
        narrative_posts:  Sample posts from the cluster.
        platform:         Target platform — twitter, reddit, or default.
        multi_variant:    If True, generate 2 variants and return the higher-scoring one.

    Returns:
        Counter-narrative response string.
    """
    sample = wrap_untrusted_content("\n".join(str(p) for p in narrative_posts[:5]))
    platform_key = platform.lower() if platform.lower() in _PLATFORM_INSTRUCTIONS else "default"
    platform_instruction = _PLATFORM_INSTRUCTIONS[platform_key]

    # Parse label JSON
    try:
        cleaned = re.sub(r"```(?:json)?|```", "", narrative_label).strip()
        parsed = json.loads(cleaned)
        label_summary = (
            f"{sanitize_untrusted_text(parsed.get('narrative_title', ''))} — "
            f"{sanitize_untrusted_text(parsed.get('narrative_description', ''))}"
        ).strip(" —")
        risk = sanitize_untrusted_text(parsed.get("risk_level", "MEDIUM"))
        recommended_action = sanitize_untrusted_text(parsed.get("recommended_action", "counter"))
    except Exception:
        label_summary = sanitize_untrusted_text(narrative_label[:300])
        risk = "MEDIUM"
        recommended_action = "counter"

    if recommended_action == "ignore":
        return "[No counter-narrative required — narrative assessed as low-risk organic discourse]"

    prompt = _build_prompt(label_summary, risk, recommended_action, sample, platform_instruction)

    try:
        candidate_a = chat_completion(prompt, model=MODEL)

        if multi_variant:
            try:
                candidate_b = chat_completion(prompt, model=MODEL)
                score_a = _score_response(candidate_a)
                score_b = _score_response(candidate_b)
                best = candidate_a if score_a >= score_b else candidate_b
                logger.info(
                    "Multi-variant: score_a=%.3f score_b=%.3f — selected %s",
                    score_a, score_b, "A" if score_a >= score_b else "B",
                )
                return best
            except Exception:
                return candidate_a   # fall back to single variant

        return candidate_a

    except LLMUnavailableError as exc:
        logger.warning("Counter-narrative generation degraded: %s", exc)
        return "Response generation temporarily unavailable"
    except Exception:
        logger.exception("Counter-narrative generation failed")
        return "Response generation failed"
