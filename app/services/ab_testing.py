"""A/B Testing for Counter-Narrative Content.

Enables systematic comparison of two content variants (A vs B) to determine
which counter-narrative format/framing performs better on a given channel.

Test lifecycle:
    1. create_test()       → generate test_id, assign variant A to channel X, B to channel Y
    2. Deployment engine uses assignments to route content
    3. record_result()     → engagement signals collected after deployment
    4. compute_winner()    → statistical comparison + winner declaration
    5. apply_learning()    → winning framing fed back into content_generator prompts

Statistical test:
    Fisher's exact test (2x2 contingency: engaged vs not-engaged, A vs B).
    p_value < 0.05 = statistically significant winner.
    Falls back to raw engagement rate comparison if scipy unavailable.

Engagement metric priority:
    1. velocity_delta (primary — did the hostile narrative slow down?)
    2. engagements (secondary — shares, clicks, replies)
    3. impressions (tertiary — reach proxy)
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.content_repository import (
    create_prompt_framing_hint,
    get_content_format_content,
    list_prompt_framing_hints,
)
from app.storage.db_provider import connect, return_connection

logger = get_logger("ab_testing")


# ── Test management ───────────────────────────────────────────────────────────

def create_test(
    narrative_id: int,
    format_id_a: int,
    format_id_b: int,
    channel_a: str,
    channel_b: str,
) -> str:
    """Create an A/B test for two content formats deployed to different channels.

    Args:
        narrative_id:   Narrative being counter-targeted.
        format_id_a:    content_formats.id for variant A.
        format_id_b:    content_formats.id for variant B.
        channel_a:      Channel to deploy variant A to (e.g. 'twitter').
        channel_b:      Channel to deploy variant B to (e.g. 'reddit').

    Returns:
        test_id (UUID string) — use to record results and compute winner.
    """
    test_id = str(uuid.uuid4())
    conn = connect()
    now = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()

    try:
        # Fetch format types for labeling
        rows = conn.execute(
            """
            SELECT id, format_type
            FROM content_formats
            WHERE id IN (?, ?) AND tenant_id = ?
            """,
            (format_id_a, format_id_b, tenant_id),
        ).fetchall()
        fmt_map = {r[0]: r[1] for r in rows}

        for variant, fmt_id, channel in [("A", format_id_a, channel_a), ("B", format_id_b, channel_b)]:
            conn.execute(
                """
                INSERT INTO ab_test_assignments
                (test_id, narrative_id, variant, format_id, format_type, channel, created_at, tenant_id)
                VALUES (?,?,?,?,?,?,?,?)
                """,
                (test_id, narrative_id, variant, fmt_id,
                 fmt_map.get(fmt_id, "unknown"), channel, now, tenant_id),
            )

        conn.commit()
        logger.info(
            "A/B test created: test_id=%s narrative=%d A=%s→%s B=%s→%s",
            test_id[:8], narrative_id,
            fmt_map.get(format_id_a, "?"), channel_a,
            fmt_map.get(format_id_b, "?"), channel_b,
        )
        return test_id
    except Exception as exc:
        logger.error("A/B test creation failed: %s", exc)
        return test_id
    finally:
        return_connection(conn)


def record_result(
    test_id: str,
    variant: str,
    impressions: int = 0,
    engagements: int = 0,
    shares: int = 0,
    velocity_delta: Optional[float] = None,
) -> bool:
    """Record engagement results for one variant of a test.

    Args:
        test_id:        Test UUID.
        variant:        'A' or 'B'.
        impressions:    Total reach (views/impressions).
        engagements:    Clicks + replies + reactions.
        shares:         Retweets / forwards / shares.
        velocity_delta: Post-deployment hostile narrative velocity change
                        (negative = good — narrative slowed down).

    Returns:
        True on success.
    """
    conn = connect()
    tenant_id = get_tenant_id()
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO ab_test_results
            (test_id, variant, impressions, engagements, shares, velocity_delta, recorded_at, tenant_id)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(test_id, variant) DO UPDATE SET
                impressions    = excluded.impressions,
                engagements    = excluded.engagements,
                shares         = excluded.shares,
                velocity_delta = excluded.velocity_delta,
                recorded_at    = excluded.recorded_at,
                tenant_id      = excluded.tenant_id
            """,
            (test_id, variant.upper(), impressions, engagements, shares, velocity_delta, now, tenant_id),
        )
        conn.commit()
        logger.debug("A/B result recorded: test=%s variant=%s eng=%d", test_id[:8], variant, engagements)
        return True
    except Exception as exc:
        logger.debug("A/B result record failed: %s", exc)
        return False
    finally:
        return_connection(conn)


def compute_winner(test_id: str) -> Dict[str, Any]:
    """Determine the winning variant for a completed A/B test.

    Uses velocity_delta as primary metric (most meaningful — did hostile narrative slow?).
    Falls back to engagement rate if velocity data is unavailable.
    Applies Fisher's exact test for statistical significance where possible.

    Returns dict with:
        test_id, winner ('A'/'B'/'TIE'/'INSUFFICIENT_DATA'),
        confidence ('HIGH'/'MEDIUM'/'LOW'), p_value, metric_used,
        variant_a, variant_b (result dicts)
    """
    conn = connect()
    tenant_id = get_tenant_id()
    try:
        rows = conn.execute(
            "SELECT variant, impressions, engagements, shares, velocity_delta "
            "FROM ab_test_results WHERE test_id=? AND tenant_id=?",
            (test_id, tenant_id),
        ).fetchall()
    finally:
        return_connection(conn)

    if len(rows) < 2:
        return {"test_id": test_id, "winner": "INSUFFICIENT_DATA",
                "reason": f"Only {len(rows)}/2 variants have results"}

    results = {r[0]: dict(r) for r in rows}
    a = results.get("A", {})
    b = results.get("B", {})

    # Primary metric: velocity_delta (lower = better — hostile narrative slowed more)
    vd_a = a.get("velocity_delta")
    vd_b = b.get("velocity_delta")
    if vd_a is not None and vd_b is not None:
        metric_used = "velocity_delta"
        score_a = -vd_a   # negate: lower velocity delta = better score
        score_b = -vd_b
    else:
        # Secondary: engagement rate
        metric_used = "engagement_rate"
        imp_a = max(1, a.get("impressions", 1))
        imp_b = max(1, b.get("impressions", 1))
        score_a = a.get("engagements", 0) / imp_a
        score_b = b.get("engagements", 0) / imp_b

    # Statistical significance
    p_value, confidence = _significance(a, b, metric_used)

    if abs(score_a - score_b) < 0.01:
        winner = "TIE"
    elif score_a > score_b:
        winner = "A"
    else:
        winner = "B"

    # Mark winner in DB
    if winner in ("A", "B"):
        _mark_winner(test_id, winner)

    result = {
        "test_id":     test_id,
        "winner":      winner,
        "confidence":  confidence,
        "p_value":     p_value,
        "metric_used": metric_used,
        "score_a":     round(score_a, 4),
        "score_b":     round(score_b, 4),
        "variant_a":   dict(a),
        "variant_b":   dict(b),
    }
    logger.info(
        "A/B winner: test=%s winner=%s confidence=%s metric=%s",
        test_id[:8], winner, confidence, metric_used,
    )
    return result


def get_test_summary(test_id: str) -> Dict[str, Any]:
    """Return full test details: assignments + results + winner."""
    conn = connect()
    tenant_id = get_tenant_id()
    try:
        assignments = conn.execute(
            "SELECT variant, format_id, format_type, channel, created_at "
            "FROM ab_test_assignments WHERE test_id=? AND tenant_id=? ORDER BY variant",
            (test_id, tenant_id),
        ).fetchall()
        results = conn.execute(
            "SELECT variant, impressions, engagements, shares, velocity_delta, winner, recorded_at "
            "FROM ab_test_results WHERE test_id=? AND tenant_id=? ORDER BY variant",
            (test_id, tenant_id),
        ).fetchall()
    finally:
        return_connection(conn)

    return {
        "test_id":     test_id,
        "assignments": [dict(r) for r in assignments],
        "results":     [dict(r) for r in results],
    }


def list_tests(narrative_id: int) -> List[Dict[str, Any]]:
    """Return all A/B tests for a narrative."""
    conn = connect()
    tenant_id = get_tenant_id()
    try:
        rows = conn.execute(
            "SELECT DISTINCT test_id, created_at FROM ab_test_assignments "
            "WHERE narrative_id=? AND tenant_id=? ORDER BY created_at DESC",
            (narrative_id, tenant_id),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        return_connection(conn)


# ── Internal ──────────────────────────────────────────────────────────────────

def _significance(a: Dict, b: Dict, metric: str) -> Tuple[Optional[float], str]:
    """Compute p-value and confidence level.

    Returns (p_value or None, confidence: 'HIGH'/'MEDIUM'/'LOW').
    """
    if metric == "engagement_rate":
        # Fisher's exact test on 2x2 contingency table
        try:
            from scipy.stats import fisher_exact  # type: ignore
            eng_a  = a.get("engagements", 0)
            non_a  = max(0, a.get("impressions", 0) - eng_a)
            eng_b  = b.get("engagements", 0)
            non_b  = max(0, b.get("impressions", 0) - eng_b)

            if eng_a + eng_b + non_a + non_b < 10:
                return None, "LOW"

            _, p = fisher_exact([[eng_a, non_a], [eng_b, non_b]])
            p = round(float(p), 4)
            if p < 0.05:
                return p, "HIGH"
            elif p < 0.20:
                return p, "MEDIUM"
            else:
                return p, "LOW"
        except ImportError:
            pass

    # Fallback: heuristic confidence based on sample size
    total = a.get("impressions", 0) + b.get("impressions", 0)
    if total >= 1000:
        return None, "MEDIUM"
    elif total >= 100:
        return None, "LOW"
    return None, "LOW"


def _mark_winner(test_id: str, winner: str) -> None:
    conn = connect()
    tenant_id = get_tenant_id()
    try:
        conn.execute(
            "UPDATE ab_test_results SET winner=0 WHERE test_id=? AND tenant_id=?",
            (test_id, tenant_id),
        )
        conn.execute(
            "UPDATE ab_test_results SET winner=1 WHERE test_id=? AND variant=? AND tenant_id=?",
            (test_id, winner, tenant_id),
        )
        conn.commit()
    except Exception:
        pass
    finally:
        return_connection(conn)


# ── Framing feedback loop ──────────────────────────────────────────────────────

def apply_learning(test_id: str) -> Dict[str, Any]:
    """Feed the winning variant's framing back into the content generator prompt store.

    Reads the winner from a completed A/B test and appends a framing hint to
    the ``prompt_framing_hints`` table. The content generator checks this table
    before building its next LLM prompt for the same narrative, biasing it
    towards the winning frame.

    Args:
        test_id: The A/B test UUID. Test must have a winner (call compute_winner first).

    Returns:
        Dict with status, test_id, winner_variant, and framing hint saved.
    """
    # Load test summary to find winner and format
    summary = get_test_summary(test_id)
    assignments = {a["variant"]: a for a in summary.get("assignments", [])}
    results = {r["variant"]: r for r in summary.get("results", [])}

    winner_variant = next(
        (r["variant"] for r in results.values() if r.get("winner")), None
    )
    if not winner_variant:
        return {
            "status": "no_winner",
            "test_id": test_id,
            "message": "No winner recorded — run compute_winner() first",
        }

    winning_assignment = assignments.get(winner_variant, {})
    format_id  = winning_assignment.get("format_id")
    format_type = winning_assignment.get("format_type", "unknown")
    narrative_id = None

    # Get narrative_id from the assignments table
    conn = connect()
    tenant_id = get_tenant_id()
    try:
        row = conn.execute(
            """
            SELECT narrative_id
            FROM ab_test_assignments
            WHERE test_id=? AND variant=? AND tenant_id=?
            LIMIT 1
            """,
            (test_id, winner_variant, tenant_id),
        ).fetchone()
        if row:
            narrative_id = row[0]
    finally:
        return_connection(conn)

    if not narrative_id or not format_id:
        return {"status": "error", "test_id": test_id, "message": "Missing narrative_id or format_id"}

    # Fetch the winning content text
    content_text = ""
    try:
        content_text = get_content_format_content(format_id)
    except Exception as exc:
        logger.debug("Could not load winning content: %s", exc)

    # Extract framing hint: first 2 sentences of winning content (concise signal)
    sentences = [s.strip() for s in content_text.replace("\n", " ").split(".") if len(s.strip()) > 20]
    framing_hint = ". ".join(sentences[:2]) + ("." if sentences else "")
    framing_hint = framing_hint[:500]

    # Persist the hint
    now = datetime.now(timezone.utc).isoformat()
    try:
        winning_result = results.get(winner_variant, {})
        winner_score = (
            winning_result.get("velocity_delta") or
            winning_result.get("engagements") or 0.0
        )
        create_prompt_framing_hint(
            narrative_id=narrative_id,
            format_type=format_type,
            framing_hint=framing_hint,
            test_id=test_id,
            winner_score=winner_score,
            created_at=now,
        )
        logger.info(
            "A/B learning applied: test=%s winner=%s narrative=%d format=%s",
            test_id[:8], winner_variant, narrative_id, format_type,
        )
    except Exception as exc:
        logger.warning("apply_learning persist failed: %s", exc)
        return {"status": "error", "test_id": test_id, "message": str(exc)}

    return {
        "status":          "applied",
        "test_id":         test_id,
        "winner_variant":  winner_variant,
        "narrative_id":    narrative_id,
        "format_type":     format_type,
        "framing_hint":    framing_hint,
    }


def get_framing_hints(narrative_id: int, format_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return stored framing hints for a narrative, newest first.

    Used by the content generator to prepend high-signal framing guidance to
    its LLM prompt. Pass format_type to restrict to a specific format.
    """
    try:
        return list_prompt_framing_hints(narrative_id, format_type)
    except Exception:
        return []
