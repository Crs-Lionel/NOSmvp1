from __future__ import annotations

import json
from typing import Any, Dict, List

from app.services.response_catalog import get_strategy_template
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection


def get_narrative_response_learnings(narrative_id: int) -> Dict[str, Any]:
    rows = _load_narrative_deployments(narrative_id)
    by_strategy: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        strategy_id = _extract_strategy_id(row.get("delivery_proof_json"))
        entry = by_strategy.setdefault(
            strategy_id,
            {
                "strategy_id": strategy_id,
                "deployments": 0,
                "reach": 0,
                "engagements": 0,
                "effective": 0,
                "neutral": 0,
                "ineffective": 0,
                "deltas": [],
            },
        )
        parsed = _parse_evaluated_status(row.get("deployment_status"))
        verdict = parsed.get("verdict")
        if verdict in {"effective", "neutral", "ineffective"}:
            entry[verdict] += 1
        if parsed.get("delta") is not None:
            entry["deltas"].append(parsed["delta"])
        metrics = _extract_normalized_metrics(row.get("delivery_proof_json"), row.get("reach_estimate"))
        entry["reach"] += int(metrics.get("reach_estimate") or 0)
        entry["engagements"] += int(metrics.get("engagements") or 0)
        entry["deployments"] += 1

    strategies = []
    for strategy_id, data in by_strategy.items():
        deployments = int(data["deployments"] or 0)
        avg_delta = round(sum(data["deltas"]) / len(data["deltas"]), 4) if data["deltas"] else 0.0
        effectiveness_rate = round(data["effective"] / deployments, 3) if deployments else 0.0
        strategies.append(
            {
                "strategy_id": strategy_id,
                "template": get_strategy_template(strategy_id),
                "deployments": deployments,
                "evaluated_deployments": int(data["effective"] + data["neutral"] + data["ineffective"]),
                "effectiveness_rate": effectiveness_rate,
                "avg_velocity_delta": avg_delta,
                "total_reach": data["reach"],
                "total_engagements": data["engagements"],
                "effective": data["effective"],
                "neutral": data["neutral"],
                "ineffective": data["ineffective"],
            }
        )
    strategies.sort(key=lambda item: (-item["effectiveness_rate"], item["avg_velocity_delta"], -item["deployments"]))

    recommended = _recommend_strategy(strategies)
    return {
        "narrative_id": narrative_id,
        "strategy_profiles": strategies,
        "recommended_strategy": recommended,
        "summary": {
            "deployments_observed": sum(item["deployments"] for item in strategies),
            "strategies_observed": len(strategies),
        },
    }


def get_strategy_effectiveness_profile(strategy_id: str) -> Dict[str, Any]:
    rows = _load_all_deployments_for_strategy(strategy_id)
    deployments = len(rows)
    effective = 0
    neutral = 0
    ineffective = 0
    deltas = []
    reach = 0
    engagements = 0
    for row in rows:
        parsed = _parse_evaluated_status(row.get("deployment_status"))
        verdict = parsed.get("verdict")
        if verdict == "effective":
            effective += 1
        elif verdict == "neutral":
            neutral += 1
        elif verdict == "ineffective":
            ineffective += 1
        if parsed.get("delta") is not None:
            deltas.append(parsed["delta"])
        metrics = _extract_normalized_metrics(row.get("delivery_proof_json"), row.get("reach_estimate"))
        reach += int(metrics.get("reach_estimate") or 0)
        engagements += int(metrics.get("engagements") or 0)

    return {
        "strategy_id": strategy_id,
        "template": get_strategy_template(strategy_id),
        "deployments": deployments,
        "effective": effective,
        "neutral": neutral,
        "ineffective": ineffective,
        "effectiveness_rate": round(effective / deployments, 3) if deployments else 0.0,
        "avg_velocity_delta": round(sum(deltas) / len(deltas), 4) if deltas else 0.0,
        "total_reach": reach,
        "total_engagements": engagements,
    }


def _recommend_strategy(strategies: List[Dict[str, Any]]) -> Dict[str, Any]:
    eligible = [
        item for item in strategies
        if item.get("strategy_id") not in {None, "", "unknown"}
        and int(item.get("evaluated_deployments") or 0) > 0
    ]
    if not eligible:
        return {
            "strategy_id": None,
            "reason": "No evaluated deployments available yet for strategy learning.",
            "confidence": "INSUFFICIENT",
        }
    top = eligible[0]
    confidence = "LOW"
    if top["evaluated_deployments"] >= 5:
        confidence = "MEDIUM"
    if top["evaluated_deployments"] >= 10:
        confidence = "HIGH"
    return {
        "strategy_id": top["strategy_id"],
        "reason": (
            f"{top['strategy_id']} has the strongest observed effectiveness rate "
            f"({top['effectiveness_rate']:.2f}) across {top['evaluated_deployments']} evaluated deployment(s)."
        ),
        "confidence": confidence,
    }


def _load_narrative_deployments(narrative_id: int) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT deployment_status, delivery_proof_json, reach_estimate
            FROM response_deployments
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            """,
            (narrative_id, get_tenant_id()),
        ).fetchall()
    finally:
        return_connection(conn)
    return [dict(row) for row in rows]


def _load_all_deployments_for_strategy(strategy_id: str) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT deployment_status, delivery_proof_json, reach_estimate
            FROM response_deployments
            WHERE tenant_id = ?
            ORDER BY created_at DESC
            """,
            (get_tenant_id(),),
        ).fetchall()
    finally:
        return_connection(conn)
    matched = []
    for row in rows:
        record = dict(row)
        if _extract_strategy_id(record.get("delivery_proof_json")) == strategy_id:
            matched.append(record)
    return matched


def _extract_strategy_id(delivery_proof_json: Any) -> str:
    try:
        parsed = json.loads(delivery_proof_json or "{}")
    except Exception:
        parsed = {}
    return str(parsed.get("strategy_id") or "unknown")


def _extract_normalized_metrics(delivery_proof_json: Any, fallback_reach: Any) -> Dict[str, Any]:
    try:
        parsed = json.loads(delivery_proof_json or "{}")
    except Exception:
        parsed = {}
    metrics = dict(parsed.get("normalized_metrics") or {})
    if "reach_estimate" not in metrics and fallback_reach not in (None, ""):
        try:
            metrics["reach_estimate"] = int(fallback_reach)
        except Exception:
            pass
    return metrics


def _parse_evaluated_status(status: Any) -> Dict[str, Any]:
    verdict = "unknown"
    delta = None
    for part in str(status or "").split(":"):
        if part in {"effective", "neutral", "ineffective"}:
            verdict = part
        if part.startswith("delta="):
            try:
                delta = float(part.replace("delta=", ""))
            except Exception:
                delta = None
    return {"verdict": verdict, "delta": delta}
