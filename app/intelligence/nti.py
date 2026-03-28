"""Narrative Threat Index (NTI) — Palantir-grade composite scoring engine.

Design principles:
  - Versioned transform pipeline: every scoring run is traceable to the
    exact weight set that produced it
  - Confidence intervals: not a point estimate — includes data completeness
  - Full explainability: every driver's contribution is broken out
  - Score history: stored in DB so any run can be replayed or audited
  - No external ratings: 100% behavioral, observed-only signals

Score range: 0–100
Tiers:
  CRITICAL  75+   Immediate action required
  HIGH      55–74  Escalate and counter
  MEDIUM    30–54  Monitor closely
  LOW        0–29  Routine monitoring
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.intelligence.nti_models import NTIDriver, NTIResult
from app.intelligence.nti_transforms import (
    NTISignal,
    actor_risk_transform,
    cib_transform,
    persistence_transform,
    platform_spread_transform,
    recency_decay_transform,
    source_unreliability_transform,
    velocity_transform,
)
from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause

logger = get_logger("nti")

# ── Default weight set v1.0 ────────────────────────────────────────────────────
# Weights sum to 1.0. Tuned for narrative threat detection; adjust via
# nti_calibration.py as analyst feedback accumulates.

DEFAULT_WEIGHTS: Dict[str, float] = {
    "cib":                  0.30,   # coordination is the strongest threat multiplier
    "velocity":             0.25,   # rapid spread demands fast response
    "source_unreliability": 0.20,   # low-credibility sources amplify disinformation
    "actor_risk":           0.15,   # known bad actors raise baseline threat
    "platform_spread":      0.10,   # cross-platform penetration is hard to counter
    # persistence not in default weights — additive bonus below
}

DEFAULT_WEIGHT_SET_NAME = "default_v1"

# Persistence adds up to +10 NTI points as an additive bonus (not multiplicative)
_PERSISTENCE_BONUS_MAX = 10.0

# Tier thresholds
_TIERS = [
    (75.0, "CRITICAL"),
    (55.0, "HIGH"),
    (30.0, "MEDIUM"),
    (0.0,  "LOW"),
]


def _tier_for(nti: float) -> str:
    for threshold, label in _TIERS:
        if nti >= threshold:
            return label
    return "LOW"


def score_narrative(
    *,
    narrative_id: str,
    cib_score: Optional[float] = None,
    velocity_multiplier: Optional[float] = None,
    source_tiers: Optional[Dict[str, str]] = None,
    actor_registry_scores: Optional[List[Dict[str, Any]]] = None,
    platform_count: Optional[int] = None,
    first_seen: Optional[datetime] = None,
    last_seen: Optional[datetime] = None,
    total_posts: Optional[int] = None,
    hours_since_last_activity: Optional[float] = None,
    weights: Optional[Dict[str, float]] = None,
    weight_set_name: str = DEFAULT_WEIGHT_SET_NAME,
) -> NTIResult:
    """Compute NTI for a narrative cluster.

    All parameters are optional — missing signals lower the confidence score
    but do not crash the computation. Pass whatever the pipeline has.

    Args:
        narrative_id:           ID of the narrative record (for logging/storage).
        cib_score:              0–1 coordination score from cib_detector.
        velocity_multiplier:    Current velocity ÷ rolling mean velocity.
        source_tiers:           {source_name: "HIGH"/"MEDIUM"/"LOW"/"UNKNOWN"}.
        actor_registry_scores:  List of actor registry dicts for matched actors
                                (behavioral risk — no external index dependency).
        platform_count:         Number of distinct platforms carrying this narrative.
        first_seen:             Datetime the narrative was first observed.
        last_seen:              Most recent observation datetime.
        total_posts:            Total post count in narrative memory.
        weights:                Override weight dict (must sum ≈ 1.0).
        weight_set_name:        Name/version of the weight set used.

    Returns:
        NTIResult with score, tier, drivers, confidence, and metadata.
    """
    w = weights if weights is not None else DEFAULT_WEIGHTS
    computed_at = datetime.now(tz=timezone.utc)

    # ── Run transforms ────────────────────────────────────────────────────────
    signals: Dict[str, NTISignal] = {
        "cib":                  cib_transform(cib_score),
        "velocity":             velocity_transform(velocity_multiplier),
        "source_unreliability": source_unreliability_transform(source_tiers),
        "actor_risk":           actor_risk_transform(actor_registry_scores),
        "platform_spread":      platform_spread_transform(platform_count),
        "persistence":          persistence_transform(first_seen, last_seen, total_posts),
        "recency_decay":        recency_decay_transform(hours_since_last_activity),
    }

    # ── Weighted composite (0–100) ────────────────────────────────────────────
    drivers: List[NTIDriver] = []
    raw_score = 0.0

    for signal_name, weight in w.items():
        sig = signals.get(signal_name)
        if sig is None:
            continue
        contribution = sig.normalized * weight * 100.0
        raw_score += contribution
        drivers.append(NTIDriver(
            signal=signal_name,
            raw_value=sig.raw_value,
            normalized=sig.normalized,
            weight=weight,
            contribution=round(contribution, 3),
            confidence=sig.confidence,
            description=sig.description,
        ))

    # Persistence: additive bonus (doesn't count toward main weights)
    persistence_sig = signals.get("persistence")
    if persistence_sig and persistence_sig.present:
        bonus = persistence_sig.normalized * _PERSISTENCE_BONUS_MAX
        raw_score += bonus
        drivers.append(NTIDriver(
            signal="persistence",
            raw_value=persistence_sig.raw_value,
            normalized=persistence_sig.normalized,
            weight=0.0,                     # additive, not weighted
            contribution=round(bonus, 3),
            confidence=persistence_sig.confidence,
            description=persistence_sig.description + f" (+{bonus:.1f} persistence bonus)",
        ))

    # ── Recency decay: multiplicative modifier on final score ─────────────────
    # Applied after weighted sum so it degrades the whole score proportionally.
    # A dormant narrative is less urgent than an active one with identical signals.
    recency_sig = signals.get("recency_decay")
    if recency_sig and recency_sig.present:
        decay_multiplier = recency_sig.normalized
        pre_decay_score = raw_score
        raw_score *= decay_multiplier
        if decay_multiplier < 1.0:
            logger.debug(
                "NTI [%s] recency decay ×%.2f applied (%.1fh since last activity)",
                narrative_id, decay_multiplier, recency_sig.raw_value or 0,
            )
            # Record the decay as an audit driver (contribution is negative)
            drivers.append(NTIDriver(
                signal="recency_decay",
                raw_value=recency_sig.raw_value,
                normalized=recency_sig.normalized,
                weight=0.0,
                contribution=round(raw_score - pre_decay_score, 3),  # negative value
                confidence=recency_sig.confidence,
                description=recency_sig.description,
            ))

    nti = max(0.0, min(100.0, raw_score))

    # ── Confidence: weighted average of present-signal confidences ────────────
    weighted_conf_sum = 0.0
    weight_total = 0.0
    for d in drivers:
        weighted_conf_sum += d.confidence * (d.weight if d.weight > 0 else 0.05)
        weight_total += d.weight if d.weight > 0 else 0.05

    confidence = (weighted_conf_sum / weight_total) if weight_total > 0 else 0.0

    # Penalise for missing signals
    missing = [name for name, sig in signals.items() if not sig.present]
    if missing:
        completeness = 1.0 - (len(missing) / len(signals))
        confidence *= completeness

    tier = _tier_for(nti)

    result = NTIResult(
        nti=round(nti, 2),
        confidence=round(confidence, 3),
        tier=tier,
        drivers=sorted(drivers, key=lambda d: d.contribution, reverse=True),
        missing_signals=missing,
        weight_set_name=weight_set_name,
        computed_at=computed_at,
    )

    logger.info(
        "NTI [%s] score=%.1f tier=%s confidence=%.2f missing=%s",
        narrative_id, nti, tier, confidence, missing or "none",
    )
    return result


def persist_nti_score(narrative_id: str, result: NTIResult) -> None:
    """Write NTI result to nti_scores table for audit and replay."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            execute(
                conn,
                f"""
                INSERT INTO nti_scores
                    (narrative_id, nti_score, confidence, tier,
                     drivers, missing_signals, weight_set_name, computed_at, tenant_id)
                VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})
                """,
                (
                    narrative_id,
                    result.nti,
                    result.confidence,
                    result.tier,
                    json.dumps([asdict(d) for d in result.drivers]),
                    json.dumps(result.missing_signals),
                    result.weight_set_name,
                    result.computed_at.isoformat(),
                    get_tenant_id(),
                ),
            )
            execute(
                conn,
                f"""
                UPDATE generated_narratives
                SET risk_level = {ph}
                WHERE id = {ph} AND tenant_id = {ph}
                """,
                (
                    result.tier,
                    narrative_id,
                    get_tenant_id(),
                ),
            )
            conn.commit()
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.warning("Failed to persist NTI score for %s: %s", narrative_id, exc)


def get_nti_score(narrative_id: str) -> Optional[Dict[str, Any]]:
    """Fetch the most recent NTI score for a narrative."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder=ph)
            row = execute(
                conn,
                f"""
                SELECT * FROM nti_scores
                WHERE narrative_id = {ph} AND {t_clause}
                ORDER BY computed_at DESC
                LIMIT 1
                """,
                (narrative_id, *t_params),
            ).fetchone()
            if row is None:
                return None
            d = dict(row)
            d["drivers"] = json.loads(d.get("drivers") or "[]")
            d["missing_signals"] = json.loads(d.get("missing_signals") or "[]")
            return d
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.debug("NTI fetch failed for %s: %s", narrative_id, exc)
        return None


def list_nti_scores(limit: int = 50, min_tier: Optional[str] = None) -> List[Dict[str, Any]]:
    """List recent NTI scores, optionally filtered by minimum tier."""
    tier_order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder=ph)
            rows = execute(
                conn,
                f"""
                SELECT DISTINCT ON (narrative_id) *
                FROM nti_scores
                WHERE {t_clause}
                ORDER BY narrative_id, computed_at DESC
                LIMIT {ph}
                """,
                (*t_params, limit * 3,),   # over-fetch then filter
            ).fetchall()
            results = [dict(r) for r in (rows or [])]
            for r in results:
                r["drivers"] = json.loads(r.get("drivers") or "[]")
                r["missing_signals"] = json.loads(r.get("missing_signals") or "[]")
            if min_tier:
                min_ord = tier_order.get(min_tier, 0)
                results = [r for r in results if tier_order.get(r.get("tier", "LOW"), 0) >= min_ord]
            return results[:limit]
        finally:
            return_connection(conn)
    except Exception:
        # SQLite doesn't support DISTINCT ON — fallback
        try:
            from app.storage.db_provider import connect, return_connection
            from app.storage.sql_backend import execute

            conn = connect()
            try:
                t_clause, t_params = tenant_clause(placeholder="?")
                rows = execute(
                    conn,
                    f"SELECT * FROM nti_scores WHERE {t_clause} ORDER BY computed_at DESC LIMIT ?",
                    (*t_params, limit),
                ).fetchall()
                results = [dict(r) for r in (rows or [])]
                for r in results:
                    r["drivers"] = json.loads(r.get("drivers") or "[]")
                    r["missing_signals"] = json.loads(r.get("missing_signals") or "[]")
                if min_tier:
                    min_ord = tier_order.get(min_tier, 0)
                    results = [r for r in results if tier_order.get(r.get("tier", "LOW"), 0) >= min_ord]
                return results
            finally:
                return_connection(conn)
        except Exception as exc:
            logger.debug("NTI list failed: %s", exc)
            return []
