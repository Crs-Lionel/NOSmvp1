from __future__ import annotations

import json
import re
from typing import Any, Dict

from app.services.approval_queue import get_format_by_id
from app.services.response_safety import analyze_response_asset
from app.services.response_verification import verify_response_asset_model
from app.storage.lineage_repository import export_lineage_report


def evaluate_response_asset(format_id: int, *, include_model_verification: bool = False) -> Dict[str, Any]:
    record = get_format_by_id(format_id)
    if not record:
        raise ValueError(f"Format {format_id} not found")

    try:
        generation_trace = json.loads(record.get("generation_trace_json") or "{}")
    except Exception:
        generation_trace = {}

    content = str(record.get("content") or "")
    format_type = str(record.get("format_type") or "unknown")
    grounding_count = int(generation_trace.get("source_grounding", {}).get("post_sample_count") or 0)
    safety = analyze_response_asset(content, format_type, grounding_count=grounding_count)
    lineage_report = export_lineage_report(target_type="content_format", target_id=str(format_id))
    lineage_chain = lineage_report.get("chain") or []

    word_count = int(record.get("word_count") or len(content.split()))
    numeric_claims = len(re.findall(r"\b\d[\d,\.%]*\b", content))
    quote_like_markers = len(re.findall(r"\"[^\"]+\"|'[^']+'", content))
    grounding_score = _grounding_score(grounding_count, numeric_claims, word_count)

    result = {
        "format_id": format_id,
        "narrative_id": record.get("narrative_id"),
        "format_type": format_type,
        "strategy_id": record.get("strategy_id"),
        "quality_score": record.get("quality_score"),
        "grounding_count": grounding_count,
        "grounding_score": grounding_score,
        "hallucination_risk": safety.get("hallucination_risk"),
        "safety_status": safety.get("status"),
        "warnings": safety.get("warnings", []),
        "notes": safety.get("notes", ""),
        "claim_profile": {
            "word_count": word_count,
            "numeric_claims": numeric_claims,
            "quote_like_markers": quote_like_markers,
        },
        "lineage": {
            "edge_count": lineage_report.get("edge_count", 0),
            "operations": sorted({edge.get("operation") for edge in lineage_chain if edge.get("operation")}),
            "source_types": sorted({edge.get("source_type") for edge in lineage_chain if edge.get("source_type")}),
        },
        "review_guidance": _review_guidance(safety.get("hallucination_risk"), grounding_score),
    }
    if include_model_verification:
        result["model_verification"] = verify_response_asset_model(
            content=content,
            format_type=format_type,
            grounding_count=grounding_count,
            warnings=safety.get("warnings", []),
        )
    return result


def _grounding_score(grounding_count: int, numeric_claims: int, word_count: int) -> float:
    base = min(1.0, grounding_count / 3)
    if numeric_claims:
        base -= min(0.5, numeric_claims * 0.15)
    if word_count > 120 and grounding_count < 2:
        base -= 0.2
    return round(max(0.0, min(1.0, base)), 2)


def _review_guidance(hallucination_risk: str | None, grounding_score: float) -> str:
    risk = str(hallucination_risk or "UNKNOWN").upper()
    if risk == "HIGH":
        return "Block for analyst verification and require stronger evidence grounding before approval."
    if risk == "MEDIUM" or grounding_score < 0.5:
        return "Require closer analyst review, especially for unsupported claims and channel fit."
    if risk == "LOW":
        return "Review normally and verify factual wording before approval."
    return "Ready for standard analyst review."
