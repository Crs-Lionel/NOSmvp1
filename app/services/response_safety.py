from __future__ import annotations

import re
from typing import Any, Dict, List


UNSUPPORTED_CLAIM_TOKENS = [
    "guaranteed",
    "proven",
    "always",
    "never",
]

UNCERTAINTY_TOKENS = [
    "maybe",
    "might",
    "reportedly",
    "unconfirmed",
]


def analyze_response_asset(
    content: str,
    format_type: str,
    *,
    grounding_count: int = 0,
) -> Dict[str, Any]:
    text = str(content or "").lower()
    warnings: List[str] = []

    if any(token in text for token in UNSUPPORTED_CLAIM_TOKENS):
        warnings.append("absolute_claim_language")
    if any(token in text for token in UNCERTAINTY_TOKENS):
        warnings.append("uncertain_language")
    if format_type in {"image_prompt", "audio_script", "video_script"}:
        warnings.append("production_brief_requires_human_verification")
    if grounding_count < 1:
        warnings.append("insufficient_source_grounding")
    if re.search(r"\b\d[\d,\.%]*\b", text) and grounding_count < 2:
        warnings.append("numeric_claim_requires_grounding")
    if len(text) > 400 and grounding_count < 2:
        warnings.append("extended_asset_low_grounding")

    if (
        "absolute_claim_language" in warnings
        or "numeric_claim_requires_grounding" in warnings
    ):
        status = "BLOCK_REVIEW"
    elif warnings:
        status = "REQUIRES_HUMAN_REVIEW"
    else:
        status = "CLEAR_FOR_ANALYST_REVIEW"

    return {
        "status": status,
        "warnings": warnings,
        "notes": _build_notes(warnings),
        "grounding_count": grounding_count,
        "hallucination_risk": _hallucination_risk(status, warnings),
    }


def _build_notes(warnings: List[str]) -> str:
    if not warnings:
        return "No automatic safety warning triggered."
    mapping = {
        "absolute_claim_language": "Absolute claim language detected; verify evidence support.",
        "uncertain_language": "Uncertain or hedged language detected; confirm factual grounding.",
        "production_brief_requires_human_verification": "Production brief asset requires human verification before downstream use.",
        "insufficient_source_grounding": "Asset has insufficient source grounding; add stronger evidence before approval.",
        "numeric_claim_requires_grounding": "Numeric claim detected without enough grounded evidence; verify before approval.",
        "extended_asset_low_grounding": "Long-form asset has weak grounding coverage; require closer analyst review.",
    }
    return " ".join(mapping.get(item, item) for item in warnings)


def _hallucination_risk(status: str, warnings: List[str]) -> str:
    if status == "BLOCK_REVIEW":
        return "HIGH"
    if "insufficient_source_grounding" in warnings or "extended_asset_low_grounding" in warnings:
        return "MEDIUM"
    if warnings:
        return "LOW"
    return "MINIMAL"
