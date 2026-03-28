from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.services.investigation_workspace import build_evidence_pack
from app.services.narrative_priority import get_priority_explanation
from app.services.response_catalog import get_strategy_template
from app.services.response_learning import get_narrative_response_learnings
from app.services.trajectory_tracker import compute_effectiveness
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection


def build_research_pack(narrative_id: int) -> Dict[str, Any]:
    evidence_pack = build_evidence_pack(narrative_id)
    priority = get_priority_explanation(narrative_id)

    narrative = evidence_pack.get("narrative") or {}
    label = narrative.get("label") or {}
    risk_factors = list(label.get("risk_factors") or [])
    evidence_samples = list(evidence_pack.get("evidence_samples") or [])
    actors = list(evidence_pack.get("actors") or [])
    trajectory = list(evidence_pack.get("trajectory") or [])
    mutations = list(evidence_pack.get("mutations") or [])
    summary = dict(evidence_pack.get("summary") or {})
    provenance = dict(evidence_pack.get("provenance") or {})

    strategy_id = _resolve_strategy_id(label.get("recommended_action"))
    response_learnings = get_narrative_response_learnings(narrative_id)
    learned_strategy = ((response_learnings.get("recommended_strategy") or {}).get("strategy_id"))
    if learned_strategy:
        strategy_id = learned_strategy
    strategy_template = get_strategy_template(strategy_id)
    response_history = _load_response_history(narrative_id)
    effectiveness = _safe_effectiveness(narrative_id)

    audience_signals = _derive_audience_signals(evidence_samples, risk_factors)
    operator_guidance = _build_operator_guidance(
        priority=priority,
        strategy_id=strategy_id,
        response_history=response_history,
        effectiveness=effectiveness,
        response_learnings=response_learnings,
    )

    return {
        "research_pack_version": "v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "narrative_id": narrative_id,
        "narrative": {
            "id": narrative.get("id"),
            "title": label.get("narrative_title") or f"Narrative {narrative_id}",
            "description": label.get("narrative_description"),
            "risk_level": narrative.get("risk_level"),
            "velocity": narrative.get("velocity"),
            "created_at": narrative.get("created_at"),
            "recommended_action": label.get("recommended_action", "counter"),
            "risk_factors": risk_factors[:8],
        },
        "priority": priority,
        "response_strategy": {
            "strategy_id": strategy_id,
            "template": strategy_template,
            "why_this_strategy": _why_this_strategy(strategy_id, priority, risk_factors),
            "learned_recommendation": response_learnings.get("recommended_strategy") or {},
            "human_review_required": True,
        },
        "evidence": {
            "summary": summary,
            "evidence_samples": evidence_samples[:8],
            "actors": actors[:8],
            "trajectory": trajectory[:8],
            "mutations": mutations[:5],
            "provenance": provenance,
        },
        "audience_signals": audience_signals,
        "response_history": {
            **response_history,
            "latest_effectiveness": effectiveness,
        },
        "response_learnings": response_learnings,
        "operator_guidance": operator_guidance,
    }


def _resolve_strategy_id(recommended_action: str | None) -> str:
    normalized = str(recommended_action or "").strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "counter": "rebuttal",
        "rebuttal": "rebuttal",
        "reframe": "reframing",
        "reframing": "reframing",
        "clarify": "clarification",
        "clarification": "clarification",
        "inoculate": "inoculation",
        "inoculation": "inoculation",
        "de_escalate": "escalation_dampening",
        "escalation_dampening": "escalation_dampening",
    }
    return mapping.get(normalized, "rebuttal")


def _safe_effectiveness(narrative_id: int) -> Dict[str, Any]:
    try:
        return compute_effectiveness(str(narrative_id)) or {}
    except Exception:
        return {}


def _load_response_history(narrative_id: int) -> Dict[str, Any]:
    conn = connect()
    try:
        tenant_id = get_tenant_id()
        format_rows = conn.execute(
            """
            SELECT format_type, approval_status, created_at
            FROM content_formats
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT 50
            """,
            (narrative_id, tenant_id),
        ).fetchall()
        deployment_rows = conn.execute(
            """
            SELECT channel, deployment_status, reach_estimate, deployed_at, delivery_proof_json
            FROM response_deployments
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT 50
            """,
            (narrative_id, tenant_id),
        ).fetchall()
    finally:
        return_connection(conn)

    formats = [dict(row) for row in format_rows]
    deployments = []
    for row in deployment_rows:
        record = dict(row)
        try:
            record["delivery_proof"] = json.loads(record.get("delivery_proof_json") or "{}")
        except Exception:
            record["delivery_proof"] = {}
        deployments.append(record)

    approved_count = sum(1 for row in formats if str(row.get("approval_status")) == "APPROVED")
    channel_counts = Counter(str(row.get("channel") or "unknown") for row in deployments)
    format_counts = Counter(str(row.get("format_type") or "unknown") for row in formats)
    normalized_metrics = [_normalized_metrics(row.get("delivery_proof") or {}) for row in deployments]

    return {
        "format_count": len(formats),
        "approved_format_count": approved_count,
        "deployment_count": len(deployments),
        "channels_used": sorted(channel_counts.keys()),
        "channel_counts": dict(channel_counts),
        "format_counts": {key: value for key, value in format_counts.items() if key != "unknown"},
        "total_reach": sum(int(row.get("reach_estimate") or 0) for row in deployments),
        "total_engagements": sum(int(metrics.get("engagements") or 0) for metrics in normalized_metrics),
        "latest_deployment_at": deployments[0].get("deployed_at") if deployments else None,
    }


def _normalized_metrics(delivery_proof: Dict[str, Any]) -> Dict[str, Any]:
    return (delivery_proof.get("normalized_metrics") or {}) if isinstance(delivery_proof, dict) else {}


def _derive_audience_signals(evidence_samples: List[str], risk_factors: List[str]) -> Dict[str, Any]:
    phrases = []
    for sample in evidence_samples[:8]:
        text = str(sample or "").strip()
        if not text:
            continue
        phrases.append(text[:140])
    recurring_terms = Counter()
    for factor in risk_factors:
        for token in str(factor or "").lower().replace("_", " ").split():
            if len(token) >= 5:
                recurring_terms[token] += 1
    return {
        "recurring_claims": phrases[:5],
        "dominant_risk_terms": [term for term, _ in recurring_terms.most_common(5)],
        "pain_points": risk_factors[:5],
    }


def _why_this_strategy(strategy_id: str, priority: Dict[str, Any], risk_factors: List[str]) -> str:
    if strategy_id == "clarification":
        return "The narrative shows ambiguity or confusion signals, so a clarification-first response is favored."
    if strategy_id == "inoculation":
        return "The narrative shows repeat or mutation risk, so preparing audiences against future variants is favored."
    if strategy_id == "escalation_dampening":
        return "The narrative appears emotionally escalatory, so de-escalatory framing is preferred."
    if strategy_id == "reframing":
        return "The narrative benefits from shifting interpretation rather than repeating the hostile frame directly."
    if priority.get("tier") in {"CRITICAL", "HIGH"} or risk_factors:
        return "The current priority and risk-factor profile support a direct rebuttal strategy grounded in evidence."
    return "A direct evidence-led rebuttal is the default strategy when no stronger alternate pattern is present."


def _build_operator_guidance(
    *,
    priority: Dict[str, Any],
    strategy_id: str,
    response_history: Dict[str, Any],
    effectiveness: Dict[str, Any],
    response_learnings: Dict[str, Any],
) -> List[str]:
    guidance = [
        f"Start from `{strategy_id}` as the primary response strategy unless analyst review selects a different framing.",
        "Use the evidence samples and provenance summary as the grounding set for generated assets.",
    ]
    escalation = priority.get("escalation_policy") or {}
    if escalation.get("operator_action"):
        guidance.append(str(escalation["operator_action"]))
    if response_history.get("deployment_count"):
        guidance.append(
            f"Prior responses exist for this narrative ({response_history['deployment_count']} deployments). "
            "Review prior outcomes before approving new assets."
        )
    attribution = str((effectiveness or {}).get("attribution") or "")
    if attribution and attribution != "INSUFFICIENT_DATA":
        guidance.append(
            f"Latest measured outcome is `{attribution}`; use this when deciding whether to reinforce, revise, or replace the current framing."
        )
    learned_strategy = (response_learnings.get("recommended_strategy") or {}).get("strategy_id")
    if learned_strategy:
        guidance.append(
            f"Observed prior deployments currently favor `{learned_strategy}` as the strongest learned strategy recommendation."
        )
    return guidance
