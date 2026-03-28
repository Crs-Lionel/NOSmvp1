"""NTI Calibration Service — weight versioning and analyst feedback loop.

This is the learning layer of the NTI system. Every analyst override is stored
and used to understand which signals are consistently over- or under-weighted.

Workflow:
  1. Analyst sees an NTI score they disagree with → calls record_analyst_feedback()
  2. Over time, suggest_weight_adjustments() analyzes the feedback corpus
  3. Analyst reviews suggestions → saves a new weight set via save_weight_set()
  4. New weight set is activated → all future scores use new weights
  5. Old scores remain in DB with their original weight_set_name for auditability

The system never auto-applies weight changes — a human must activate them.
"""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
from typing import Any, Dict, List, Optional

from app.intelligence.nti import DEFAULT_WEIGHTS, DEFAULT_WEIGHT_SET_NAME  # noqa: F401
from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id

logger = get_logger("nti_calibration")

_CSV_REQUIRED_COLUMNS = {"event_id", "label_risk_score"}
_CSV_TIER_MAP = {
    "low": "LOW",
    "medium": "MEDIUM",
    "high": "HIGH",
    "critical": "CRITICAL",
}
_TIER_ORD = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def _tenant_id() -> str:
    return get_tenant_id()


def default_csv_analyst_id(csv_path: str | Path) -> str:
    path = Path(csv_path)
    return f"csv:{path.stem}"


def _average_ranks(values: List[float]) -> List[float]:
    indexed = sorted(enumerate(values), key=lambda item: item[1])
    ranks = [0.0] * len(values)
    pos = 0
    while pos < len(indexed):
        end = pos
        while end + 1 < len(indexed) and indexed[end + 1][1] == indexed[pos][1]:
            end += 1
        avg_rank = (pos + end + 2) / 2.0
        for i in range(pos, end + 1):
            ranks[indexed[i][0]] = avg_rank
        pos = end + 1
    return ranks


def _pearson_correlation(xs: List[float], ys: List[float]) -> Optional[float]:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def spearman_rank_correlation(xs: List[float], ys: List[float]) -> Optional[float]:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    return _pearson_correlation(_average_ranks(xs), _average_ranks(ys))


def _correlation_interpretation(value: Optional[float]) -> str:
    if value is None:
        return "Not enough matched scored narratives to compute correlation."
    abs_value = abs(value)
    if abs_value >= 0.9:
        strength = "very strong"
    elif abs_value >= 0.7:
        strength = "strong"
    elif abs_value >= 0.4:
        strength = "moderate"
    else:
        strength = "weak"
    direction = "positive" if value >= 0 else "negative"
    return f"{strength.capitalize()} {direction} rank agreement between NTI and analyst labels."


def _csv_reason(row: Dict[str, str]) -> str:
    parts = ["csv import"]
    ntype = (row.get("label_narrative_type") or "").strip()
    sentiment = (row.get("label_sentiment") or "").strip()
    notes = (row.get("label_notes") or "").strip()
    if ntype:
        parts.append(f"type={ntype}")
    if sentiment:
        parts.append(f"sentiment={sentiment}")
    if notes:
        parts.append(notes)
    return " | ".join(parts)


def _validate_csv_rows(rows: List[Dict[str, str]]) -> None:
    if not rows:
        raise ValueError("Labels CSV is empty.")

    missing_columns = sorted(_CSV_REQUIRED_COLUMNS - set(rows[0].keys()))
    if missing_columns:
        raise ValueError(f"Labels CSV missing required columns: {', '.join(missing_columns)}")

    for index, row in enumerate(rows, start=2):
        event_id = (row.get("event_id") or "").strip()
        label = (row.get("label_risk_score") or "").strip().lower()
        if not event_id:
            raise ValueError(f"Row {index}: event_id is required")
        if not label:
            raise ValueError(f"Row {index}: label_risk_score is required")
        if label not in _CSV_TIER_MAP:
            raise ValueError(
                f"Row {index}: label_risk_score must be one of low, medium, high, critical"
            )


def _feedback_exists(conn, narrative_id: str, analyst_id: str) -> bool:
    from app.storage.sql_backend import execute

    row = execute(
        conn,
        """
        SELECT 1
        FROM nti_analyst_feedback
        WHERE narrative_id = ? AND analyst_id = ? AND tenant_id = ?
        LIMIT 1
        """,
        (narrative_id, analyst_id, _tenant_id()),
    ).fetchone()
    return row is not None


def _resolve_scored_narrative(conn, event_id: str) -> Optional[Dict[str, Any]]:
    from app.services.tenant_context import tenant_clause
    from app.storage.sql_backend import execute

    t_clause, t_params = tenant_clause(placeholder="?")
    row = execute(
        conn,
        f"""
        SELECT narrative_id, nti_score, tier
        FROM nti_scores
        WHERE narrative_id = ? AND {t_clause}
        ORDER BY computed_at DESC
        LIMIT 1
        """,
        (event_id, *t_params),
    ).fetchone()
    if row:
        return {
            "narrative_id": str(row["narrative_id"]),
            "nti_score": float(row["nti_score"]),
            "tier": row["tier"],
            "match_type": "event_id",
        }

    event_row = execute(
        conn,
        f"""
        SELECT legacy_narrative_id
        FROM narrative_events
        WHERE event_id = ? AND {t_clause}
        LIMIT 1
        """,
        (event_id, *t_params),
    ).fetchone()
    if event_row is None or event_row["legacy_narrative_id"] is None:
        return None

    narrative_id = str(event_row["legacy_narrative_id"])
    score_row = execute(
        conn,
        f"""
        SELECT narrative_id, nti_score, tier
        FROM nti_scores
        WHERE narrative_id = ? AND {t_clause}
        ORDER BY computed_at DESC
        LIMIT 1
        """,
        (narrative_id, *t_params),
    ).fetchone()
    if score_row is None:
        return None

    return {
        "narrative_id": str(score_row["narrative_id"]),
        "nti_score": float(score_row["nti_score"]),
        "tier": score_row["tier"],
        "match_type": "legacy_narrative_id",
    }


def import_csv_calibration_labels(
    csv_path: str | Path,
    analyst_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Import labeled CSV rows into analyst feedback and compute calibration metrics."""
    from app.storage.db_provider import connect, return_connection
    from app.storage.sql_backend import execute

    path = Path(csv_path)
    rows = list(csv.DictReader(path.open("r", newline="", encoding="utf-8")))
    _validate_csv_rows(rows)

    analyst = analyst_id or default_csv_analyst_id(path)
    label_distribution = Counter()
    narrative_type_distribution = Counter()
    sentiment_distribution = Counter()
    unmatched: List[Dict[str, str]] = []
    imported = 0
    duplicates = 0
    matched = 0
    nti_values: List[float] = []
    label_values: List[float] = []

    conn = connect()
    try:
        for row in rows:
            label = (row.get("label_risk_score") or "").strip().lower()
            event_id = (row.get("event_id") or "").strip()
            label_distribution[label] += 1
            if row.get("label_narrative_type"):
                narrative_type_distribution[(row.get("label_narrative_type") or "").strip().lower()] += 1
            if row.get("label_sentiment"):
                sentiment_distribution[(row.get("label_sentiment") or "").strip().lower()] += 1

            resolved = _resolve_scored_narrative(conn, event_id)
            if resolved is None:
                unmatched.append({"event_id": event_id, "reason": "no scored narrative match"})
                continue

            matched += 1
            narrative_id = resolved["narrative_id"]
            if _feedback_exists(conn, narrative_id, analyst):
                duplicates += 1
            else:
                execute(
                    conn,
                    """
                    INSERT INTO nti_analyst_feedback
                        (narrative_id, analyst_id, original_nti, override_tier, reason, created_at, tenant_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        narrative_id,
                        analyst,
                        resolved["nti_score"],
                        _CSV_TIER_MAP[label],
                        _csv_reason(row),
                        datetime.now(tz=timezone.utc).isoformat(),
                        _tenant_id(),
                    ),
                )
                imported += 1

            nti_values.append(float(resolved["nti_score"]))
            label_values.append(float(_TIER_ORD[_CSV_TIER_MAP[label]]))

        conn.commit()
    finally:
        return_connection(conn)

    correlation = spearman_rank_correlation(nti_values, label_values)
    return {
        "csv_path": str(path),
        "analyst_id": analyst,
        "total_labeled_rows": len(rows),
        "matched_rows": matched,
        "imported_rows": imported,
        "duplicate_rows": duplicates,
        "unmatched_rows": len(unmatched),
        "unmatched_examples": unmatched[:10],
        "label_distribution": dict(sorted(label_distribution.items())),
        "narrative_type_distribution": dict(sorted(narrative_type_distribution.items())),
        "sentiment_distribution": dict(sorted(sentiment_distribution.items())),
        "spearman_correlation": correlation,
        "correlation_interpretation": _correlation_interpretation(correlation),
    }


# ── Weight set management ──────────────────────────────────────────────────────

def get_active_weights() -> tuple[Dict[str, float], str]:
    """Return (weights_dict, weight_set_name) for the currently active weight set.

    Falls back to DEFAULT_WEIGHTS if no active set is found in DB.
    """
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute

        conn = connect()
        try:
            tenant_id = _tenant_id()
            row = execute(
                conn,
                "SELECT name, weights FROM nti_weight_sets WHERE active = 1 AND tenant_id = ? LIMIT 1",
                (tenant_id,),
            ).fetchone()
            if row:
                weights = json.loads(row["weights"])
                return weights, row["name"]
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.debug("Could not load active weight set: %s", exc)

    return dict(DEFAULT_WEIGHTS), DEFAULT_WEIGHT_SET_NAME


def save_weight_set(
    name: str,
    weights: Dict[str, float],
    notes: str = "",
    activate: bool = False,
) -> bool:
    """Save a named weight set to DB.

    Args:
        name:     Unique name/version identifier (e.g., "calibrated_v2").
        weights:  Dict of {signal_name: float}, must roughly sum to 1.0.
        notes:    Human-readable description of why this set was created.
        activate: If True, immediately make this the active set.

    Returns True on success.
    """
    total = sum(weights.values())
    if not (0.85 <= total <= 1.15):
        logger.warning(
            "Weight set '%s' sums to %.3f — expected ~1.0. Saving anyway.", name, total
        )

    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        tenant_id = _tenant_id()
        conn = connect()
        try:
            if activate:
                execute(
                    conn,
                    f"UPDATE nti_weight_sets SET active = 0 WHERE tenant_id = {ph}",
                    (tenant_id,),
                )
            execute(
                conn,
                f"""
                INSERT INTO nti_weight_sets (name, weights, notes, active, created_at, tenant_id)
                VALUES ({ph},{ph},{ph},{ph},{ph},{ph})
                ON CONFLICT(tenant_id, name) DO UPDATE SET
                    weights    = excluded.weights,
                    notes      = excluded.notes,
                    active     = excluded.active,
                    created_at = excluded.created_at
                """,
                (
                    name,
                    json.dumps(weights),
                    notes,
                    1 if activate else 0,
                    datetime.now(tz=timezone.utc).isoformat(),
                    tenant_id,
                ),
            )
            conn.commit()
            logger.info("Weight set '%s' saved%s", name, " and activated" if activate else "")
            return True
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.error("Failed to save weight set '%s': %s", name, exc)
        return False


def activate_weight_set(name: str) -> bool:
    """Make the named weight set the active one for all future scoring."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        tenant_id = _tenant_id()
        conn = connect()
        try:
            current = execute(
                conn,
                f"SELECT 1 FROM nti_weight_sets WHERE name = {ph} AND tenant_id = {ph} LIMIT 1",
                (name, tenant_id),
            ).fetchone()
            if current is None:
                return False

            execute(conn, f"UPDATE nti_weight_sets SET active = 0 WHERE tenant_id = {ph}", (tenant_id,))
            execute(
                conn,
                f"UPDATE nti_weight_sets SET active = 1 WHERE name = {ph} AND tenant_id = {ph}",
                (name, tenant_id),
            )
            conn.commit()
            logger.info("Activated weight set '%s'", name)
            return True
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.error("Failed to activate weight set '%s': %s", name, exc)
        return False


def list_weight_sets() -> List[Dict[str, Any]]:
    """Return all saved weight sets."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute

        conn = connect()
        try:
            tenant_id = _tenant_id()
            rows = execute(
                conn,
                "SELECT name, weights, notes, active, created_at FROM nti_weight_sets WHERE tenant_id = ? ORDER BY created_at DESC",
                (tenant_id,),
            ).fetchall()
            result = []
            for r in (rows or []):
                d = dict(r)
                d["weights"] = json.loads(d.get("weights") or "{}")
                result.append(d)
            return result
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.debug("Failed to list weight sets: %s", exc)
        return []


# ── Analyst feedback ───────────────────────────────────────────────────────────

def record_analyst_feedback(
    narrative_id: str,
    override_tier: str,
    reason: str = "",
    analyst_id: str = "analyst",
    original_nti: Optional[float] = None,
) -> bool:
    """Record an analyst's disagreement with an NTI score.

    Args:
        narrative_id:  The narrative the analyst is reviewing.
        override_tier: Analyst's assessment (LOW/MEDIUM/HIGH/CRITICAL).
        reason:        Free-text explanation.
        analyst_id:    Identifier for the analyst (for multi-user systems).
        original_nti:  The NTI score the analyst is overriding (auto-fetched if None).

    Returns True on success.
    """
    if original_nti is None:
        try:
            from app.intelligence.nti import get_nti_score
            score_row = get_nti_score(narrative_id)
            original_nti = score_row.get("nti_score") if score_row else None
        except Exception:
            pass

    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            tenant_id = get_tenant_id()
            execute(
                conn,
                f"""
                INSERT INTO nti_analyst_feedback
                    (narrative_id, analyst_id, original_nti, override_tier, reason, created_at, tenant_id)
                VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph})
                """,
                (
                    narrative_id,
                    analyst_id,
                    original_nti,
                    override_tier.upper(),
                    reason,
                    datetime.now(tz=timezone.utc).isoformat(),
                    tenant_id,
                ),
            )
            conn.commit()
            logger.info(
                "Analyst feedback recorded: narrative=%s override=%s original_nti=%s",
                narrative_id, override_tier, original_nti,
            )
            return True
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.error("Failed to record feedback for %s: %s", narrative_id, exc)
        return False


def get_feedback_summary() -> Dict[str, Any]:
    """Aggregate statistics on analyst overrides.

    Returns counts and direction of overrides (upgraded / downgraded).
    Used to understand calibration health.
    """
    _tier_ord = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute
        from app.services.tenant_context import get_tenant_id

        conn = connect()
        try:
            tenant_id = get_tenant_id()
            rows = execute(
                conn,
                """
                SELECT f.narrative_id, f.original_nti, f.override_tier, f.created_at,
                       s.tier as original_tier
                FROM nti_analyst_feedback f
                LEFT JOIN nti_scores s ON s.narrative_id = f.narrative_id AND s.tenant_id = ?
                WHERE f.tenant_id = ?
                ORDER BY f.created_at DESC
                """,
                (tenant_id, tenant_id),
            ).fetchall()
        finally:
            return_connection(conn)

        if not rows:
            return {"total": 0, "upgraded": 0, "downgraded": 0, "agreed": 0}

        total = len(rows)
        upgraded = downgraded = agreed = 0
        for r in rows:
            orig_ord = _tier_ord.get(r["original_tier"] or "LOW", 0)
            over_ord = _tier_ord.get(r["override_tier"] or "LOW", 0)
            if over_ord > orig_ord:
                upgraded += 1
            elif over_ord < orig_ord:
                downgraded += 1
            else:
                agreed += 1

        return {
            "total": total,
            "upgraded": upgraded,       # analyst thinks score was too low
            "downgraded": downgraded,   # analyst thinks score was too high
            "agreed": agreed,
            "upgrade_rate": round(upgraded / total, 3) if total else 0.0,
            "downgrade_rate": round(downgraded / total, 3) if total else 0.0,
        }
    except Exception as exc:
        logger.debug("Feedback summary failed: %s", exc)
        return {"total": 0, "upgraded": 0, "downgraded": 0, "agreed": 0}


def suggest_weight_adjustments() -> Dict[str, Any]:
    """Analyze feedback to suggest weight changes.

    Logic:
    - If analysts consistently upgrade scores → signals are under-weighted
      (CIB/velocity are probably being missed)
    - If analysts consistently downgrade → some signal is over-firing
    - Returns a suggested new weight dict and a narrative explanation

    NOTE: Returns suggestions only. Human must call save_weight_set() to apply.
    """
    summary = get_feedback_summary()
    total = summary.get("total", 0)

    if total < 10:
        return {
            "suggestion": "Not enough feedback data yet (need ≥10 overrides)",
            "min_feedback_needed": 10,
            "current_feedback": total,
            "suggested_weights": None,
        }

    upgrade_rate   = summary.get("upgrade_rate", 0.0)
    downgrade_rate = summary.get("downgrade_rate", 0.0)

    current_weights, _ = get_active_weights()
    suggested = dict(current_weights)
    notes = []

    if upgrade_rate > 0.40:
        # Analysts think we're missing threats — increase CIB and velocity sensitivity
        suggested["cib"]      = min(0.40, suggested.get("cib", 0.30) * 1.15)
        suggested["velocity"] = min(0.35, suggested.get("velocity", 0.25) * 1.10)
        notes.append(f"Upgrade rate {upgrade_rate:.0%} — increased CIB and velocity weights")

    if downgrade_rate > 0.40:
        # Analysts think we're over-flagging — reduce source_unreliability sensitivity
        suggested["source_unreliability"] = max(0.10, suggested.get("source_unreliability", 0.20) * 0.85)
        notes.append(f"Downgrade rate {downgrade_rate:.0%} — reduced source_unreliability weight")

    # Re-normalize to sum to 1.0
    total_w = sum(suggested.values())
    if total_w > 0:
        suggested = {k: round(v / total_w, 4) for k, v in suggested.items()}

    return {
        "suggestion": " | ".join(notes) or "Weights appear well-calibrated",
        "upgrade_rate": upgrade_rate,
        "downgrade_rate": downgrade_rate,
        "feedback_count": total,
        "suggested_weights": suggested,
        "action": "Call save_weight_set(name, suggested_weights, activate=True) to apply",
    }


# ── Score replay ───────────────────────────────────────────────────────────────

def replay_scores(
    weight_set_name: str,
    weights: Optional[Dict[str, float]] = None,
    limit: int = 200,
) -> Dict[str, Any]:
    """Re-score all historical narratives using a given weight set.

    This is the core calibration tool: after saving a new weight set, run
    replay to see what the last N narratives would have scored under the
    new weights — without touching the live active weight set.

    Args:
        weight_set_name: Name tag for this replay run (stored in nti_scores).
        weights:         Weight dict to use. If None, loads by weight_set_name from DB.
        limit:           Maximum number of historical narratives to replay.

    Returns:
        Summary dict with tier distribution, avg score, and delta vs original scores.
    """
    from app.intelligence.nti import score_narrative, persist_nti_score, list_nti_scores

    # Resolve weights
    if weights is None:
        try:
            from app.storage.db_provider import connect, return_connection
            from app.storage.sql_backend import execute, is_postgres

            ph = "%s" if is_postgres() else "?"
            tenant_id = _tenant_id()
            conn = connect()
            try:
                row = execute(
                    conn,
                    f"SELECT weights FROM nti_weight_sets WHERE name = {ph} AND tenant_id = {ph} LIMIT 1",
                    (weight_set_name, tenant_id),
                ).fetchone()
                weights = json.loads(row["weights"]) if row else None
            finally:
                return_connection(conn)
        except Exception as exc:
            logger.error("Could not load weight set '%s': %s", weight_set_name, exc)
            return {"error": f"Weight set '{weight_set_name}' not found"}

    if not weights:
        return {"error": f"Weight set '{weight_set_name}' has no weights"}

    # Load existing NTI scores to replay
    existing = list_nti_scores(limit=limit)
    if not existing:
        return {"replayed": 0, "message": "No existing NTI scores to replay"}

    replayed = 0
    tier_counts: Dict[str, int] = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    nti_sum = 0.0
    delta_sum = 0.0
    upgrades = downgrades = unchanged = 0
    _tier_ord = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

    for row in existing:
        narrative_id = row.get("narrative_id")
        if not narrative_id:
            continue

        # Re-score using same signals stored in drivers, with new weights
        # We reconstruct normalized values from stored drivers
        driver_map: Dict[str, float] = {}
        for d in (row.get("drivers") or []):
            if isinstance(d, dict):
                driver_map[d.get("signal", "")] = d.get("normalized", 0.0)

        result = score_narrative(
            narrative_id=narrative_id,
            cib_score=driver_map.get("cib"),
            velocity_multiplier=driver_map.get("velocity", 0.0) * 5.0 if driver_map.get("velocity") is not None else None,
            weights=weights,
            weight_set_name=f"{weight_set_name}__replay",
        )

        persist_nti_score(narrative_id, result)
        replayed += 1
        tier_counts[result.tier] = tier_counts.get(result.tier, 0) + 1
        nti_sum += result.nti

        # Compare to original
        orig_tier = row.get("tier", "LOW")
        new_ord = _tier_ord.get(result.tier, 0)
        orig_ord = _tier_ord.get(orig_tier, 0)
        delta_sum += result.nti - (row.get("nti_score") or 0.0)
        if new_ord > orig_ord:
            upgrades += 1
        elif new_ord < orig_ord:
            downgrades += 1
        else:
            unchanged += 1

    avg_nti = round(nti_sum / replayed, 2) if replayed else 0.0
    avg_delta = round(delta_sum / replayed, 2) if replayed else 0.0

    summary = {
        "weight_set_name": weight_set_name,
        "replayed": replayed,
        "tier_distribution": tier_counts,
        "avg_nti": avg_nti,
        "avg_delta_vs_original": avg_delta,
        "tier_changes": {
            "upgrades": upgrades,       # new weights scored higher
            "downgrades": downgrades,   # new weights scored lower
            "unchanged": unchanged,
        },
        "interpretation": (
            f"New weights score {avg_delta:+.1f} pts vs original on average. "
            + (f"{upgrades} narratives upgraded, {downgrades} downgraded." if upgrades or downgrades else "No tier changes.")
        ),
    }
    logger.info(
        "Score replay complete: weight_set=%s replayed=%d avg_nti=%.1f avg_delta=%+.1f",
        weight_set_name, replayed, avg_nti, avg_delta,
    )
    return summary


# ── Score drift alerting ───────────────────────────────────────────────────────

# Drift is measured as the percentage of narratives that change tier after
# a calibration replay, compared to the previous active weight set.
# If drift exceeds _DRIFT_THRESHOLD, a warning is emitted and the alert
# pipeline is notified.
_DRIFT_THRESHOLD = 0.30   # 30% tier change rate = significant calibration drift


def detect_score_drift(
    new_weight_set_name: str,
    limit: int = 100,
) -> Dict[str, Any]:
    """Compare a new weight set against the current active set for score drift.

    Runs a replay with the new weights and measures how many narrative tiers
    change compared to their current (active-weights) scores.

    If drift exceeds _DRIFT_THRESHOLD (30%), emits a WARNING log and fires
    an alert so analysts are aware before activating the new weight set.

    Args:
        new_weight_set_name: Name of the weight set to evaluate.
        limit:               Number of narratives to sample for comparison.

    Returns:
        Dict with:
            drift_rate          — fraction of narratives that changed tier (0–1)
            significant         — True if drift_rate > threshold
            upgrades            — narratives scored higher by new weights
            downgrades          — narratives scored lower by new weights
            unchanged           — narratives with same tier
            threshold           — the configured drift threshold
            recommendation      — human-readable guidance
    """
    # Run replay to get new-weight scores
    replay_result = replay_scores(new_weight_set_name, limit=limit)
    if "error" in replay_result:
        return {"error": replay_result["error"]}

    replayed    = replay_result.get("replayed", 0)
    tier_changes = replay_result.get("tier_changes", {})
    upgrades    = tier_changes.get("upgrades", 0)
    downgrades  = tier_changes.get("downgrades", 0)
    unchanged   = tier_changes.get("unchanged", 0)

    if replayed == 0:
        return {
            "drift_rate": 0.0, "significant": False,
            "upgrades": 0, "downgrades": 0, "unchanged": 0,
            "threshold": _DRIFT_THRESHOLD,
            "recommendation": "No narratives to compare",
        }

    changed     = upgrades + downgrades
    drift_rate  = round(changed / replayed, 3)
    significant = drift_rate >= _DRIFT_THRESHOLD

    if significant:
        logger.warning(
            "Score drift ALERT: weight_set='%s' drift_rate=%.1f%% "
            "(%d/%d narratives changed tier) — review before activating",
            new_weight_set_name, drift_rate * 100, changed, replayed,
        )
        # Fire alert via alerting pipeline
        try:
            from app.services.alerting import _fire_webhook, _append_to_alert_log
            from datetime import datetime, timezone
            payload = {
                "fired_at":    datetime.now(timezone.utc).isoformat(),
                "type":        "score_drift",
                "severity":    "warning",
                "weight_set":  new_weight_set_name,
                "drift_rate":  drift_rate,
                "upgrades":    upgrades,
                "downgrades":  downgrades,
                "unchanged":   unchanged,
                "replayed":    replayed,
                "message": (
                    f"NTI score drift detected: {drift_rate:.1%} of narratives change tier "
                    f"with weight set '{new_weight_set_name}' "
                    f"({upgrades} upgraded, {downgrades} downgraded). "
                    f"Review before activating this weight set."
                ),
            }
            _append_to_alert_log(payload)
            _fire_webhook(payload)
        except Exception as exc:
            logger.debug("Score drift alert fire failed: %s", exc)

        recommendation = (
            f"CAUTION: {drift_rate:.1%} tier change rate exceeds the {_DRIFT_THRESHOLD:.0%} threshold. "
            f"Review the {downgrades} downgraded and {upgrades} upgraded narratives "
            f"before activating '{new_weight_set_name}'."
        )
    else:
        recommendation = (
            f"Drift rate {drift_rate:.1%} is within the safe threshold ({_DRIFT_THRESHOLD:.0%}). "
            f"Weight set '{new_weight_set_name}' is safe to activate."
        )

    logger.info(
        "Score drift check: weight_set='%s' drift=%.1f%% significant=%s",
        new_weight_set_name, drift_rate * 100, significant,
    )

    return {
        "drift_rate":      drift_rate,
        "significant":     significant,
        "upgrades":        upgrades,
        "downgrades":      downgrades,
        "unchanged":       unchanged,
        "replayed":        replayed,
        "threshold":       _DRIFT_THRESHOLD,
        "recommendation":  recommendation,
        "avg_delta":       replay_result.get("avg_delta_vs_original", 0.0),
    }
