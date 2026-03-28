from __future__ import annotations

import json
from typing import Any, Dict, Iterable

from app.config.llm_config import MODEL
from app.services.llm_service import LLMUnavailableError, chat_completion, truncate_prompt, wrap_untrusted_content


_VERIFICATION_PROMPT = """
You are reviewing a generated response asset for factual grounding and hallucination risk.

Return ONLY valid JSON with these keys:
- verdict: one of VERIFIED_ENOUGH, NEEDS_STRONGER_GROUNDING, BLOCK_REVIEW
- confidence: one of LOW, MEDIUM, HIGH
- rationale: short sentence
- evidence_gap: short sentence
- unsupported_claims: array of short strings

Asset format: {format_type}
Grounding sample count: {grounding_count}
Existing warnings: {warnings}

Asset content:
{content}
""".strip()


def verify_response_asset_model(
    *,
    content: str,
    format_type: str,
    grounding_count: int,
    warnings: Iterable[str] | None = None,
) -> Dict[str, Any]:
    prompt = _VERIFICATION_PROMPT.format(
        format_type=format_type,
        grounding_count=int(grounding_count or 0),
        warnings=", ".join(str(item) for item in (warnings or [])) or "none",
        content=wrap_untrusted_content(content),
    )
    try:
        raw = chat_completion(truncate_prompt(prompt), model=MODEL)
    except LLMUnavailableError as exc:
        return {
            "available": False,
            "mode": "fallback_unavailable",
            "model": MODEL,
            "status": "UNAVAILABLE",
            "reason": str(exc),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "mode": "fallback_error",
            "model": MODEL,
            "status": "ERROR",
            "reason": str(exc),
        }

    parsed = _parse_json(raw)
    if not parsed:
        return {
            "available": False,
            "mode": "fallback_parse_error",
            "model": MODEL,
            "status": "PARSE_ERROR",
            "raw_excerpt": str(raw or "")[:200],
        }

    return {
        "available": True,
        "mode": "model_reviewed",
        "model": MODEL,
        "status": "OK",
        "verdict": str(parsed.get("verdict") or "NEEDS_STRONGER_GROUNDING").upper(),
        "confidence": str(parsed.get("confidence") or "LOW").upper(),
        "rationale": str(parsed.get("rationale") or "").strip(),
        "evidence_gap": str(parsed.get("evidence_gap") or "").strip(),
        "unsupported_claims": [str(item) for item in (parsed.get("unsupported_claims") or []) if str(item).strip()],
    }


def _parse_json(raw: Any) -> Dict[str, Any]:
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            return {}
    return {}
