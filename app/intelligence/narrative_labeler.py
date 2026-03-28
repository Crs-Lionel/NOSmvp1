"""Narrative labeler — LLM-powered cluster classification.

Context injection:
  - CIB score surfaced in the prompt when coordination is detected
  - Source reliability tier included as credibility signal
  - Structured JSON output with expanded risk fields
"""

import json
import re
from typing import List, Optional

from app.config.llm_config import MODEL
from app.services.llm_service import (
    LLMUnavailableError,
    chat_completion,
    sanitize_untrusted_text,
    wrap_untrusted_content,
)
from app.services.logger import get_logger

logger = get_logger("narrative_labeler")


def _get_political_context() -> str:
    """Return optional political context string for prompt injection."""
    return ""


def _get_cib_context(cib_score: Optional[float], cib_signals: Optional[List[str]]) -> str:
    if not cib_score or cib_score < 0.3:
        return ""
    level = "HIGH" if cib_score >= 0.6 else "MODERATE"
    signals_str = ", ".join(cib_signals or []) or "cross-platform synchrony"
    return (
        f"COORDINATION ALERT: CIB score {cib_score:.2f} ({level}) — "
        f"signals: {signals_str}. This narrative may be artificially amplified."
    )


def _get_reliability_context(source_tiers: Optional[dict]) -> str:
    if not source_tiers:
        return ""
    lines = []
    for src, tier in list(source_tiers.items())[:5]:
        lines.append(f"  {sanitize_untrusted_text(src)}: {sanitize_untrusted_text(tier)}")
    return "SOURCE RELIABILITY:\n" + "\n".join(lines)


def label_cluster(
    texts: List[str],
    cib_score: Optional[float] = None,
    cib_signals: Optional[List[str]] = None,
    source_tiers: Optional[dict] = None,
) -> str:
    """Label a narrative cluster with full context injection.

    Args:
        texts:        Sample posts from the cluster.
        cib_score:    CIB coordination score (0-1), if computed.
        cib_signals:  List of CIB signal strings.
        source_tiers: Dict of {source_name: reliability_tier}.

    Returns:
        JSON string with narrative_title, narrative_description, sentiment,
        risk_level, risk_factors, coordinated, political_actors.
    """
    if not texts:
        return json.dumps({"narrative_title": "Empty cluster", "risk_level": "LOW"})

    sample = wrap_untrusted_content("\n".join(texts[:10]))
    cib_ctx = _get_cib_context(cib_score, cib_signals)
    reliability_ctx = _get_reliability_context(source_tiers)

    context_block = "\n\n".join(
        block for block in [cib_ctx, reliability_ctx] if block
    )
    context_section = f"\n\nADDITIONAL INTELLIGENCE CONTEXT:\n{context_block}" if context_block else ""

    prompt = f"""You are a pro-India geopolitical narrative analysis system dedicated to securing national interest.

The following posts belong to the SAME narrative cluster.{context_section}

Analyze the narrative and return STRICT JSON with these fields:
  narrative_title        (string, max 10 words)
  narrative_description  (string, 2-3 sentences)
  sentiment              (one of: positive, negative, neutral, mixed)
  risk_level             (one of: LOW, MEDIUM, HIGH, CRITICAL)
  risk_factors           (list of strings — specific reasons for the risk level)
  coordinated            (boolean — true if artificially amplified)
  political_actors       (list of strings — parties/govts/orgs driving this narrative)
  recommended_action     (one of: monitor, counter, escalate, ignore)
  psychological_vectors  (list of strings — emotions this narrative exploits, from: FEAR, ANGER, PRIDE, DISGUST, HOPE, OUTRAGE, ANXIETY, GRIEF)
  locations              (list of strings — country names or regions this narrative is anchored to)

Risk level guidance:
  CRITICAL — coordinated foreign influence operation or imminent threat to national security
  HIGH     — anti-pluralist or populist political actor driving divisive narrative; CIB score > 0.6
  MEDIUM   — unverified claims circulating at scale; CIB score 0.3-0.6
  LOW      — organic discourse, low amplification

POSTS:
{sample}

Return only valid JSON. No explanation outside the JSON block."""

    try:
        return chat_completion(prompt, model=MODEL)
    except LLMUnavailableError as exc:
        logger.warning("Narrative labeling degraded: %s", exc)
        return json.dumps({"narrative_title": "Labeling unavailable", "risk_level": "MEDIUM"})
    except Exception:
        logger.exception("Narrative labeling failed")
        return json.dumps({"narrative_title": "Labeling failed", "risk_level": "MEDIUM"})


def parse_label(label_str: str) -> dict:
    """Safely parse the LLM label JSON. Returns dict with at minimum risk_level."""
    try:
        # Strip markdown code fences if present
        cleaned = re.sub(r"```(?:json)?|```", "", label_str).strip()
        return json.loads(cleaned)
    except Exception:
        pass
    # Fallback: try to find JSON block
    match = re.search(r"\{.*\}", label_str, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except Exception:
            pass
    return {"narrative_title": label_str[:100], "risk_level": "LOW"}
