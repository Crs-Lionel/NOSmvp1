"""Narrative Lifecycle State Machine.

Each narrative cluster progresses through states that describe its trajectory:

    EMERGING  — newly detected, low post count, low velocity
    GROWING   — velocity increasing, spread accelerating
    PEAK      — maximum velocity reached
    DECLINING — velocity falling after peak, still above baseline
    DORMANT   — no recent activity (recency decay exhausted)

Transition logic (evaluated each pipeline run):

    EMERGING  → GROWING   : velocity > GROW_THRESHOLD  OR  post_count > EMERGE_POSTS
    GROWING   → PEAK      : velocity >= PEAK_THRESHOLD
    PEAK      → DECLINING : velocity < PEAK_THRESHOLD  AND  seen before at PEAK
    DECLINING → DORMANT   : hours_since_active > DORMANT_HOURS
    DORMANT   → EMERGING  : new posts detected (post_count increase after dormant)

Any state can jump directly to PEAK on extreme velocity spike.

Thresholds are intentionally conservative — raise them as calibration data arrives.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection

logger = get_logger("narrative_lifecycle")

# ── Thresholds ────────────────────────────────────────────────────────────────
GROW_VELOCITY      = 0.3    # velocity above this → GROWING
PEAK_VELOCITY      = 0.7    # velocity above this → PEAK
EMERGE_POSTS       = 10     # post count above this → at least GROWING
DORMANT_HOURS      = 72.0   # hours with no activity → DORMANT


# ── State definitions ─────────────────────────────────────────────────────────
STATES = ("EMERGING", "GROWING", "PEAK", "DECLINING", "DORMANT")


def _next_state(
    current: str,
    velocity: float,
    post_count: int,
    hours_since_active: Optional[float],
    new_posts_detected: bool,
) -> tuple[str, str]:
    """Compute the next state and the trigger label.

    Returns (new_state, trigger).
    """
    cur = (current or "EMERGING").upper()
    if cur not in STATES:
        cur = "EMERGING"

    # Dormancy check — overrides everything
    if hours_since_active is not None and hours_since_active > DORMANT_HOURS:
        if cur != "DORMANT":
            return "DORMANT", "inactivity"
        # Revival from dormant
        if new_posts_detected:
            return "EMERGING", "revival"
        return "DORMANT", "no_change"

    # Extreme spike — jump straight to PEAK from anywhere
    if velocity >= PEAK_VELOCITY and cur not in ("PEAK",):
        return "PEAK", "velocity_spike"

    # State-specific transitions
    if cur == "EMERGING":
        if velocity >= GROW_VELOCITY or post_count >= EMERGE_POSTS:
            return "GROWING", "growth_signal"
        return "EMERGING", "no_change"

    if cur == "GROWING":
        if velocity >= PEAK_VELOCITY:
            return "PEAK", "velocity_spike"
        return "GROWING", "no_change"

    if cur == "PEAK":
        if velocity < GROW_VELOCITY:
            return "DECLINING", "velocity_drop"
        return "PEAK", "no_change"

    if cur == "DECLINING":
        if velocity >= PEAK_VELOCITY:
            return "PEAK", "resurgence"
        return "DECLINING", "no_change"

    if cur == "DORMANT":
        if new_posts_detected:
            return "EMERGING", "revival"
        return "DORMANT", "no_change"

    return cur, "no_change"


def advance_lifecycle(
    narrative_id: int,
    velocity: float,
    post_count: int,
    hours_since_active: Optional[float],
    nti_score: Optional[float] = None,
) -> str:
    """Advance the lifecycle state for a narrative.

    Reads current state from DB, computes next state, writes transition record
    if state changed, and returns the final state string.

    Args:
        narrative_id:       generated_narratives.id
        velocity:           current velocity multiplier (0.0 – 1.0+)
        post_count:         number of posts in this pipeline run's cluster
        hours_since_active: hours since last_seen (from narrative_memory)
        nti_score:          current NTI score (for audit log)

    Returns:
        Current lifecycle state after potential transition (e.g. "GROWING").
    """
    conn = connect()
    try:
        tenant_id = get_tenant_id()
        # Read current state
        row = conn.execute(
            "SELECT lifecycle_state FROM generated_narratives WHERE id = ? AND tenant_id = ? LIMIT 1",
            (narrative_id, tenant_id),
        ).fetchone()

        if row is None:
            logger.debug("Lifecycle: narrative %s not found", narrative_id)
            return "EMERGING"

        current_state = (row[0] or "EMERGING").upper()

        # Determine if new posts were detected (post_count > 0 after dormant)
        new_posts_detected = post_count > 0

        next_state, trigger = _next_state(
            current_state,
            velocity,
            post_count,
            hours_since_active,
            new_posts_detected,
        )

        now = datetime.now(timezone.utc).isoformat()

        if next_state != current_state:
            logger.info(
                "Narrative %s lifecycle: %s → %s (trigger=%s vel=%.2f posts=%d)",
                narrative_id, current_state, next_state, trigger, velocity, post_count,
            )

            # Update narrative record
            conn.execute(
                "UPDATE generated_narratives SET lifecycle_state=?, lifecycle_updated_at=? WHERE id=? AND tenant_id=?",
                (next_state, now, narrative_id, tenant_id),
            )

            # Append transition log
            conn.execute(
                """
                INSERT INTO lifecycle_transitions
                (narrative_id, from_state, to_state, trigger, velocity, post_count, nti_score, created_at, tenant_id)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (narrative_id, current_state, next_state, trigger,
                 round(velocity, 4), post_count, nti_score, now, tenant_id),
            )
            conn.commit()

        return next_state

    except Exception as exc:
        logger.error("Lifecycle advance failed for narrative %s: %s", narrative_id, exc)
        return "EMERGING"
    finally:
        return_connection(conn)


def get_lifecycle_history(narrative_id: int) -> list:
    """Return the full transition history for a narrative."""
    conn = connect()
    try:
        tenant_id = get_tenant_id()
        rows = conn.execute(
            """
            SELECT from_state, to_state, trigger, velocity, post_count, nti_score, created_at
            FROM lifecycle_transitions
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at ASC
            """,
            (narrative_id, tenant_id),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Lifecycle history fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def get_narratives_by_state(state: str, limit: int = 50) -> list:
    """Return narratives currently in a given lifecycle state."""
    conn = connect()
    try:
        tenant_id = get_tenant_id()
        rows = conn.execute(
            """
            SELECT id, label, risk_level, velocity, lifecycle_state, lifecycle_updated_at, created_at
            FROM generated_narratives
            WHERE lifecycle_state = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (state.upper(), tenant_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Narratives by state fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)
