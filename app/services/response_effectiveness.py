"""Response effectiveness tracker.

Measures whether a deployed counter-narrative reduced the narrative's velocity.

Algorithm:
  - Record baseline velocity at deployment time
  - Check velocity again EVAL_WINDOW_HOURS later
  - Compute delta = post_velocity - pre_velocity
  - If delta < -0.2 → EFFECTIVE (velocity dropped)
  - If delta between -0.2 and +0.2 → NEUTRAL
  - If delta > +0.2 → INEFFECTIVE (narrative accelerated)

Results are stored in the response_deployments table as metadata.
"""

import json
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres

logger = get_logger("response_effectiveness")

EVAL_WINDOW_HOURS = 2      # check effectiveness 2h after deployment
EFFECTIVE_THRESHOLD = -0.2  # velocity must drop by at least 0.2x to count as effective
INEFFECTIVE_THRESHOLD = 0.2 # velocity increase above this = ineffective


def record_pre_deployment_velocity(response_id: int, velocity: float) -> None:
    """Store the velocity snapshot taken immediately before a response is deployed."""
    ph = _ph()
    now = datetime.now(timezone.utc).isoformat()
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=ph)
        execute(
            conn,
            f"""
            UPDATE response_deployments
            SET deployment_status = {ph}
            WHERE response_id = {ph}
              AND {t_clause}
            """,
            (
                f"deployed:pre_velocity={velocity:.4f}:at={now}",
                response_id,
                *t_params,
            ),
        )
        conn.commit()
    except Exception as exc:
        logger.debug("pre-deployment velocity record failed: %s", exc)
    finally:
        return_connection(conn)


def evaluate_pending_deployments() -> Dict[str, Any]:
    """Evaluate all deployments that are old enough for effectiveness measurement.

    Called periodically by the purge worker (reuses its scheduling).
    Returns summary of evaluations performed.
    """
    ph = _ph()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=EVAL_WINDOW_HOURS)).isoformat()
    conn = connect()
    results = {"evaluated": 0, "effective": 0, "neutral": 0, "ineffective": 0}

    try:
        t_clause, t_params = tenant_clause(placeholder=ph)
        rows = execute(
            conn,
            f"""
            SELECT id, response_id, narrative_id, deployment_status, created_at
            FROM response_deployments
            WHERE deployment_status LIKE 'deployed:pre_velocity=%'
              AND created_at <= {ph}
              AND {t_clause}
            LIMIT 50
            """,
            (cutoff, *t_params),
        ).fetchall()

        for row in rows:
            row = dict(row)
            pre_velocity = _parse_pre_velocity(row["deployment_status"])
            if pre_velocity is None:
                continue

            try:
                post_velocity = _get_narrative_velocity(row["narrative_id"])
            except Exception:
                continue

            delta = post_velocity - pre_velocity
            if delta < EFFECTIVE_THRESHOLD:
                verdict = "effective"
                results["effective"] += 1
            elif delta > INEFFECTIVE_THRESHOLD:
                verdict = "ineffective"
                results["ineffective"] += 1
            else:
                verdict = "neutral"
                results["neutral"] += 1

            execute(
                conn,
                f"""
                UPDATE response_deployments
                SET deployment_status = {ph}
                WHERE id = {ph} AND {t_clause}
                """,
                (
                    f"evaluated:{verdict}:pre={pre_velocity:.4f}:post={post_velocity:.4f}:delta={delta:.4f}",
                    row["id"],
                    *t_params,
                ),
            )
            results["evaluated"] += 1

        conn.commit()
    except Exception as exc:
        logger.debug("Effectiveness evaluation failed: %s", exc)
    finally:
        return_connection(conn)

    if results["evaluated"] > 0:
        logger.info("Effectiveness evaluation: %s", results)
    return results


def get_effectiveness_summary() -> Dict[str, Any]:
    """Return aggregate effectiveness statistics for all evaluated deployments."""
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=_ph())
        rows = execute(
            conn,
            f"""
            SELECT channel, deployment_status, delivery_proof_json, reach_estimate
            FROM response_deployments
            WHERE deployment_status LIKE 'evaluated:%' AND {t_clause}
            """,
            t_params,
        ).fetchall()

        counts = {"effective": 0, "neutral": 0, "ineffective": 0}
        deltas = []
        by_channel: Dict[str, Dict[str, Any]] = {}
        by_format: Dict[str, Dict[str, Any]] = {}
        by_strategy: Dict[str, Dict[str, Any]] = {}
        for raw_row in rows:
            row = dict(raw_row)
            parsed = parse_evaluated_status(row.get("deployment_status", ""))
            verdict = parsed.get("verdict")
            if verdict in counts:
                counts[verdict] += 1
            if parsed.get("delta") is not None:
                deltas.append(parsed["delta"])

            channel = row.get("channel") or "unknown"
            format_type = _extract_format_type(row.get("delivery_proof_json"))
            strategy_id = _extract_strategy_id(row.get("delivery_proof_json"))
            normalized_metrics = _extract_normalized_metrics(
                row.get("delivery_proof_json"),
                fallback_reach=row.get("reach_estimate"),
            )
            _accumulate_breakdown(by_channel, channel, verdict, parsed.get("delta"), normalized_metrics)
            _accumulate_breakdown(by_format, format_type, verdict, parsed.get("delta"), normalized_metrics)
            _accumulate_breakdown(by_strategy, strategy_id, verdict, parsed.get("delta"), normalized_metrics)

        total = sum(counts.values())
        confidence_label = _confidence_label(total)
        maturity = _maturity_window(total)
        avg_delta = round(sum(deltas) / len(deltas), 4) if deltas else 0.0
        baseline_comparison = _baseline_comparison(avg_delta, total)
        return {
            "total_evaluated": total,
            "effective": counts["effective"],
            "neutral": counts["neutral"],
            "ineffective": counts["ineffective"],
            "effectiveness_rate": round(counts["effective"] / total, 3) if total else 0.0,
            "avg_velocity_delta": avg_delta,
            "confidence_label": confidence_label,
            "maturity": maturity,
            "observed_change": {
                "avg_velocity_delta": avg_delta,
                "total_evaluated": total,
            },
            "inferred_contribution": _inferred_contribution_label(total, avg_delta),
            "baseline_comparison": baseline_comparison,
            "inference_guidance": _inference_guidance(total, avg_delta),
            "by_channel": _finalize_breakdown(by_channel),
            "by_format": _finalize_breakdown(by_format),
            "by_strategy": _finalize_breakdown(by_strategy),
        }
    except Exception as exc:
        logger.debug("Effectiveness summary failed: %s", exc)
        return {"total_evaluated": 0, "effectiveness_rate": 0.0}
    finally:
        return_connection(conn)


def get_effectiveness_methodology() -> Dict[str, Any]:
    return {
        "evaluation_window_hours": EVAL_WINDOW_HOURS,
        "effective_threshold": EFFECTIVE_THRESHOLD,
        "ineffective_threshold": INEFFECTIVE_THRESHOLD,
        "observed_change": "Measured from pre-deployment velocity to post-window velocity.",
        "inferred_contribution": (
            "Use with caution. Aggregates show observed changes after deployment, "
            "but they do not prove sole causality."
        ),
        "baseline_comparison": (
            "Current portfolio performance is compared against a neutral baseline "
            "of zero average velocity change after deployment."
        ),
        "insufficient_data_rule": "Low sample sizes should be treated as emerging evidence, not strong proof.",
    }


def get_outcome_next_steps(selected_effectiveness: Dict[str, Any] | None) -> List[str]:
    if not selected_effectiveness:
        return ["Select a narrative outcome to receive guidance."]

    attribution = str(selected_effectiveness.get("attribution") or "INSUFFICIENT_DATA").upper()
    if attribution == "CAUSAL":
        return [
            "Maintain the current response package while monitoring for mutation or reactivation.",
            "Preserve the winning framing as a reusable strategy template.",
            "Watch for spillover onto adjacent channels before reducing response pressure.",
        ]
    if attribution == "CONTRIBUTING":
        return [
            "Keep the current response live and expand to one additional well-matched channel.",
            "Test a stronger framing variant against the current asset package.",
            "Recheck channel fit and timing before the next deployment wave.",
        ]
    if attribution == "ORGANIC_DECAY":
        return [
            "Reduce manual effort and continue monitoring for recurrence.",
            "Avoid over-claiming impact; capture the case as organic decline with light intervention.",
            "Preserve evidence and shift analyst attention to higher-pressure narratives.",
        ]
    if attribution == "NEUTRAL_OR_WORSE":
        return [
            "Pause and reassess the response package before the next deployment.",
            "Review factual framing, channel selection, and audience fit.",
            "Escalate for strategy adjustment if the narrative continues accelerating.",
        ]
    return [
        "Wait for the measurement window to mature before drawing conclusions.",
        "Use observed changes as directional signal only, not outcome proof.",
        "Ensure additional trajectory snapshots are collected before escalating claims.",
    ]


def parse_evaluated_status(status: str) -> Dict[str, Any]:
    verdict = "unknown"
    pre = None
    post = None
    delta = None
    parts = str(status or "").split(":")
    if len(parts) >= 2 and parts[0] == "evaluated":
        verdict = parts[1]
    for part in parts:
        if part.startswith("pre="):
            pre = _safe_float(part.replace("pre=", ""))
        elif part.startswith("post="):
            post = _safe_float(part.replace("post=", ""))
        elif part.startswith("delta="):
            delta = _safe_float(part.replace("delta=", ""))
    return {"verdict": verdict, "pre": pre, "post": post, "delta": delta}


def _get_narrative_velocity(narrative_id: int) -> float:
    """Get current velocity for the specific narrative by computing recent activity."""
    try:
        from app.intelligence.narrative_velocity import detect_velocity
        return float(detect_velocity(narrative_id=narrative_id))
    except Exception:
        return 1.0


def _parse_pre_velocity(status: str) -> Optional[float]:
    for part in status.split(":"):
        if part.startswith("pre_velocity="):
            try:
                return float(part.replace("pre_velocity=", ""))
            except ValueError:
                pass
    return None


def _ph() -> str:
    return "%s" if is_postgres() else "?"


def _safe_float(value: str) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _confidence_label(total_evaluated: int) -> str:
    if total_evaluated >= 25:
        return "HIGH"
    if total_evaluated >= 10:
        return "MEDIUM"
    if total_evaluated >= 1:
        return "LOW"
    return "INSUFFICIENT"


def _maturity_window(total_evaluated: int) -> str:
    if total_evaluated >= 25:
        return "established"
    if total_evaluated >= 10:
        return "developing"
    if total_evaluated >= 1:
        return "emerging"
    return "insufficient_data"


def _inference_guidance(total_evaluated: int, avg_delta: float) -> str:
    if total_evaluated >= 25:
        if avg_delta < -0.1:
            return "Observed changes outperform the neutral baseline and are strong enough for directional operational learning."
        return "Observed changes are strong enough for directional operational learning, but baseline outperformance is limited."
    if total_evaluated >= 10:
        return "Observed changes support tentative operational learning but should be validated further against a broader baseline."
    if total_evaluated >= 1:
        return "Observed changes are early signal only; do not over-attribute causality."
    return "No evaluated deployments yet."


def _extract_format_type(delivery_proof_json: str | None) -> str:
    try:
        parsed = json.loads(delivery_proof_json or "{}")
    except Exception:
        parsed = {}
    return parsed.get("format_type") or "unknown"


def _extract_strategy_id(delivery_proof_json: str | None) -> str:
    try:
        parsed = json.loads(delivery_proof_json or "{}")
    except Exception:
        parsed = {}
    return parsed.get("strategy_id") or "unknown"


def _extract_normalized_metrics(delivery_proof_json: str | None, *, fallback_reach: Any = None) -> Dict[str, int]:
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


def _accumulate_breakdown(
    bucket: Dict[str, Dict[str, Any]],
    key: str,
    verdict: str,
    delta: Optional[float],
    normalized_metrics: Dict[str, int] | None = None,
) -> None:
    entry = bucket.setdefault(
        key,
        {
            "effective": 0,
            "neutral": 0,
            "ineffective": 0,
            "total": 0,
            "deltas": [],
            "reach": 0,
            "engagements": 0,
            "clicks": 0,
            "shares": 0,
        },
    )
    if verdict in {"effective", "neutral", "ineffective"}:
        entry[verdict] += 1
        entry["total"] += 1
    if delta is not None:
        entry["deltas"].append(delta)
    metrics = normalized_metrics or {}
    entry["reach"] += int(metrics.get("reach_estimate") or 0)
    entry["engagements"] += int(metrics.get("engagements") or 0)
    entry["clicks"] += int(metrics.get("clicks") or 0)
    entry["shares"] += int(metrics.get("shares") or 0)


def _finalize_breakdown(bucket: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    results = []
    for key, value in bucket.items():
        total = value["total"]
        deltas = value["deltas"]
        results.append(
            {
                "key": key,
                "total_evaluated": total,
                "effective": value["effective"],
                "neutral": value["neutral"],
                "ineffective": value["ineffective"],
                "effectiveness_rate": round(value["effective"] / total, 3) if total else 0.0,
                "avg_velocity_delta": round(sum(deltas) / len(deltas), 4) if deltas else 0.0,
                "total_reach": int(value["reach"]),
                "avg_reach": round(value["reach"] / total, 2) if total else 0.0,
                "total_engagements": int(value["engagements"]),
                "avg_engagements": round(value["engagements"] / total, 2) if total else 0.0,
                "total_clicks": int(value["clicks"]),
                "total_shares": int(value["shares"]),
            }
        )
    return sorted(results, key=lambda row: (-row["total_evaluated"], row["key"]))


def _baseline_comparison(avg_delta: float, total_evaluated: int) -> Dict[str, Any]:
    if total_evaluated == 0:
        return {
            "baseline": "neutral_velocity_change",
            "outperforming_baseline": False,
            "summary": "No evaluated deployments yet.",
        }
    outperforming = avg_delta < 0.0
    return {
        "baseline": "neutral_velocity_change",
        "outperforming_baseline": outperforming,
        "summary": (
            "Portfolio responses are reducing velocity relative to the neutral baseline."
            if outperforming
            else "Portfolio responses are not yet outperforming the neutral baseline."
        ),
    }


def _inferred_contribution_label(total_evaluated: int, avg_delta: float) -> str:
    if total_evaluated == 0:
        return "INSUFFICIENT_DATA"
    if total_evaluated < 10:
        return "EARLY_SIGNAL"
    if avg_delta < -0.1:
        return "TENTATIVE_POSITIVE_CONTRIBUTION"
    if avg_delta > 0.1:
        return "NEGATIVE_OR_UNCLEAR_CONTRIBUTION"
    return "MIXED_OR_NEUTRAL_CONTRIBUTION"
