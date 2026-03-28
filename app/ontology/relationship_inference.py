"""Relationship inference — discovers edges not directly observable per-cluster.

Runs periodically (after pipeline cycles) and mines the full ontology graph
for structural patterns that imply relationships:

  CO_OCCURS   — Two actors appear together in >= N narratives
  ORIGINATES  — Actor with highest appearance count in a narrative cluster
                is inferred as the likely originator
  INFLUENCES  — Directional influence: actor A "influences" actor B when A
                consistently originates narratives that B later amplifies
                (lead-follower temporal pattern)

Unlike pipeline_writer (which writes per-cluster), this runs across the full
historical graph and finds cross-cluster patterns.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Tuple  # noqa: F401 — Tuple used in infer_influence_edges

from app.ontology.pipeline_writer import upsert_relationship
from app.services.logger import get_logger

logger = get_logger("relationship_inference")

# Minimum co-occurrences to infer a CO_OCCURS edge
CO_OCCUR_MIN = 3

# Minimum appearance fraction to infer ORIGINATES
ORIGINATE_FRACTION = 0.6


def _load_narrative_actor_pairs(cursor) -> List[Tuple[str, List[str]]]:
    """Load (narrative_id, actor_ids_list) for all narratives with actors."""
    try:
        cursor.execute(
            """
            SELECT id, actor_ids
            FROM ont_narratives
            WHERE jsonb_array_length(actor_ids) > 0
            ORDER BY last_seen DESC
            LIMIT 5000
            """
        )
        rows = cursor.fetchall()
        result = []
        for narr_id, actor_ids_raw in rows:
            actors = actor_ids_raw if isinstance(actor_ids_raw, list) else \
                     json.loads(actor_ids_raw) if actor_ids_raw else []
            if actors:
                result.append((narr_id, actors))
        return result
    except Exception:
        logger.exception("Failed to load narrative-actor pairs")
        return []


def infer_co_occurrence_edges(cursor) -> int:
    """Find actor pairs that appear together frequently → CO_OCCURS edges."""
    pairs = _load_narrative_actor_pairs(cursor)
    if not pairs:
        return 0

    # Count co-occurrences
    co_count: Dict[Tuple[str, str], int] = defaultdict(int)
    for _, actors in pairs:
        unique = list(set(actors))
        for i, a in enumerate(unique):
            for b in unique[i + 1:]:
                key = (min(a, b), max(a, b))  # canonical ordering
                co_count[key] += 1

    edges_written = 0
    for (aid_a, aid_b), count in co_count.items():
        if count < CO_OCCUR_MIN:
            continue
        strength = min(1.0, count / 20.0)  # saturates at 20 co-occurrences
        upsert_relationship(
            cursor,
            from_id=aid_a,
            from_type="ACTOR",
            to_id=aid_b,
            to_type="ACTOR",
            rel_type="CO_OCCURS",
            strength=strength,
            source="inference_co_occur",
            evidence={"co_occurrence_count": count},
        )
        edges_written += 1

    return edges_written


def infer_originator_edges(cursor) -> int:
    """Infer ORIGINATES edges for the dominant actor in each narrative."""
    pairs = _load_narrative_actor_pairs(cursor)
    if not pairs:
        return 0

    edges_written = 0
    for narr_id, actors in pairs:
        if len(actors) < 2:
            # Only one actor → trivially the originator
            if actors:
                upsert_relationship(
                    cursor,
                    from_id=actors[0],
                    from_type="ACTOR",
                    to_id=narr_id,
                    to_type="NARRATIVE",
                    rel_type="ORIGINATES",
                    strength=1.0,
                    source="inference_originator",
                )
                edges_written += 1
            continue

        # Count appearances per actor across ALL narratives
        actor_counts: Dict[str, int] = defaultdict(int)
        for _, narr_actors in pairs:
            for a in narr_actors:
                if a in actors:
                    actor_counts[a] += 1

        total = sum(actor_counts.values())
        if total == 0:
            continue

        top_actor = max(actor_counts, key=actor_counts.get)  # type: ignore[arg-type]
        fraction = actor_counts[top_actor] / total

        if fraction >= ORIGINATE_FRACTION:
            upsert_relationship(
                cursor,
                from_id=top_actor,
                from_type="ACTOR",
                to_id=narr_id,
                to_type="NARRATIVE",
                rel_type="ORIGINATES",
                strength=fraction,
                source="inference_originator",
                evidence={"fraction": round(fraction, 3), "total_appearances": total},
            )
            edges_written += 1

    return edges_written


def infer_influence_edges(cursor) -> int:
    """Infer directional INFLUENCES edges from ORIGINATES + AMPLIFIES patterns.

    Pattern: Actor A ORIGINATES narrative X, and Actor B AMPLIFIES narrative X
    where A != B. This implies A's content is being amplified by B, i.e.
    A influences B (A is the information source, B is a spreader).

    Strength is proportional to how many shared narratives exhibit this pattern,
    normalized to [0, 1].

    Only written when the pattern is observed across >= 2 narratives (to avoid
    noise from single coincidental co-amplification).
    """
    try:
        # Load all ORIGINATES edges (actor → narrative)
        cursor.execute(
            """
            SELECT from_id AS actor_id, to_id AS narrative_id
            FROM ont_relationships
            WHERE rel_type = 'ORIGINATES' AND from_type = 'ACTOR'
            ORDER BY observed_at DESC
            LIMIT 2000
            """
        )
        originates_rows = cursor.fetchall() or []
    except Exception:
        logger.exception("infer_influence_edges: failed to load ORIGINATES edges")
        return 0

    if not originates_rows:
        return 0

    # Build {narrative_id → originator_actor_id}
    narrative_to_originator: Dict[str, str] = {}
    for row in originates_rows:
        narr_id = row[1] if isinstance(row, (list, tuple)) else row["narrative_id"]
        act_id  = row[0] if isinstance(row, (list, tuple)) else row["actor_id"]
        narrative_to_originator[narr_id] = act_id

    try:
        # Load all AMPLIFIES edges (actor → narrative)
        cursor.execute(
            """
            SELECT from_id AS actor_id, to_id AS narrative_id
            FROM ont_relationships
            WHERE rel_type = 'AMPLIFIES' AND from_type = 'ACTOR'
            ORDER BY observed_at DESC
            LIMIT 5000
            """
        )
        amplifies_rows = cursor.fetchall() or []
    except Exception:
        logger.exception("infer_influence_edges: failed to load AMPLIFIES edges")
        return 0

    # Count how many shared narratives (originator_A, amplifier_B) co-appear
    influence_count: Dict[Tuple[str, str], int] = defaultdict(int)
    for row in amplifies_rows:
        amplifier_id  = row[0] if isinstance(row, (list, tuple)) else row["actor_id"]
        narr_id       = row[1] if isinstance(row, (list, tuple)) else row["narrative_id"]
        originator_id = narrative_to_originator.get(narr_id)
        if originator_id and originator_id != amplifier_id:
            # originator → influences → amplifier
            influence_count[(originator_id, amplifier_id)] += 1

    edges_written = 0
    for (origin_id, amplifier_id), count in influence_count.items():
        if count < 2:
            continue   # require >= 2 shared narratives to write the edge
        strength = min(1.0, count / 15.0)  # saturates at 15 shared narratives
        upsert_relationship(
            cursor,
            from_id=origin_id,
            from_type="ACTOR",
            to_id=amplifier_id,
            to_type="ACTOR",
            rel_type="INFLUENCES",
            strength=strength,
            source="inference_influence",
            evidence={"shared_narrative_count": count},
        )
        edges_written += 1

    return edges_written


def infer_location_edges(cursor) -> int:
    """Infer OBSERVED_IN (Narrative → Location) edges from platform metadata.

    Pattern: if an actor's registered platform is a country-specific platform
    (e.g., weibo → China, vk → Russia), infer the narrative was observed there.
    Also mines post metadata country_code fields stored in content previews.

    This is a heuristic inference — strength is set low (0.3) to distinguish
    from directly observed location data (strength 0.8+).
    """
    PLATFORM_COUNTRY_MAP = {
        "weibo":    ("China",        "CN"),
        "vk":       ("Russia",       "RU"),
        "twitter": ("Global", "UN"),
        "parler":   ("United States","US"),
        "truth social": ("United States", "US"),
        "rumble":   ("United States","US"),
    }

    import hashlib as _hashlib

    edges_written = 0
    try:
        # Get narratives with SPREADS_ON edges pointing to known geo-associated platforms
        for platform_name, (country_name, cc) in PLATFORM_COUNTRY_MAP.items():
            platform_id = _hashlib.md5(platform_name.lower().encode()).hexdigest()
            location_id = _hashlib.md5(country_name.lower().encode()).hexdigest()

            cursor.execute(
                """
                SELECT r.from_id
                FROM ont_relationships r
                WHERE r.to_id = %s
                  AND r.rel_type = 'SPREADS_ON'
                  AND r.from_type = 'NARRATIVE'
                ORDER BY r.strength DESC
                LIMIT 500
                """,
                (platform_id,),
            )
            rows = cursor.fetchall() or []
            for (narr_id,) in rows:
                upsert_relationship(
                    cursor,
                    from_id=narr_id,
                    from_type="NARRATIVE",
                    to_id=location_id,
                    to_type="LOCATION",
                    rel_type="OBSERVED_IN",
                    strength=0.3,
                    source="inference_location",
                    evidence={"platform": platform_name, "country_code": cc},
                )
                edges_written += 1
    except Exception:
        logger.exception("infer_location_edges failed")

    return edges_written


def infer_effectiveness_edges(cursor) -> int:
    """Update Action outcomes based on NTI delta after deployment.

    Pattern: if a narrative's NTI declined by >= 10 points in the 72h after
    an Action was deployed against it, mark the action as EFFECTIVE.

    This runs as a delayed inference — safe to call repeatedly as NTI
    trajectory snapshots accumulate.
    """
    from app.ontology.action_writer import update_action_outcome

    updated = 0
    try:
        cursor.execute(
            """
            SELECT id, nti_at_action, narrative_id
            FROM ont_actions
            WHERE outcome = 'UNKNOWN'
              AND nti_at_action IS NOT NULL
              AND deployed_at IS NOT NULL
              AND deployed_at < NOW() - INTERVAL '72 hours'
            LIMIT 200
            """
        )
        actions = cursor.fetchall() or []
    except Exception:
        # SQLite fallback
        try:
            cursor.execute(
                """
                SELECT id, nti_at_action, narrative_id
                FROM ont_actions
                WHERE outcome = 'UNKNOWN'
                  AND nti_at_action IS NOT NULL
                LIMIT 200
                """
            )
            actions = cursor.fetchall() or []
        except Exception:
            return 0

    for row in actions:
        action_id, nti_before, narr_id = row[0], row[1], row[2]
        if not narr_id:
            continue

        # Get current NTI for the narrative
        try:
            cursor.execute(
                "SELECT nti_score FROM ont_narratives WHERE id = %s", (narr_id,)
            )
            res = cursor.fetchone()
        except Exception:
            try:
                cursor.execute(
                    "SELECT nti_score FROM ont_narratives WHERE id = ?", (narr_id,)
                )
                res = cursor.fetchone()
            except Exception:
                continue

        if not res or res[0] is None:
            continue

        nti_now = float(res[0])
        delta = float(nti_before) - nti_now
        outcome = "EFFECTIVE" if delta >= 10 else ("INEFFECTIVE" if delta <= -5 else "UNKNOWN")

        if outcome != "UNKNOWN":
            update_action_outcome(cursor, action_id, outcome, nti_now)
            updated += 1

    return updated


def infer_trigger_edges(cursor) -> int:
    """Infer TRIGGERS (Event → Narrative) edges from temporal correlation.

    Pattern: if a narrative cluster's first_seen is within ±72h of a real-world
    event in the same geographic region, infer the event may have triggered
    the narrative.

    Evidence stored on the edge: time_delta_hours (positive = narrative after
    event = reactive; negative = narrative before event = pre-positioning).
    Pre-positioned narratives (delta < 0) are the most alarming signal.
    """
    TRIGGER_WINDOW_HOURS = 72
    edges_written = 0

    try:
        # Load recent events with occurred_at
        cursor.execute(
            """
            SELECT id, event_type, occurred_at, location_id
            FROM ont_events
            WHERE occurred_at IS NOT NULL
            ORDER BY occurred_at DESC
            LIMIT 500
            """
        )
        events = cursor.fetchall() or []
    except Exception:
        logger.exception("infer_trigger_edges: failed to load events")
        return 0

    for event_row in events:
        event_id, event_type, occurred_at, location_id = (
            event_row[0], event_row[1], event_row[2], event_row[3]
        )
        if not occurred_at:
            continue

        try:
            # Find narratives whose first_seen is within ±72h of this event
            cursor.execute(
                """
                SELECT id, first_seen, nti_score
                FROM ont_narratives
                WHERE first_seen IS NOT NULL
                  AND ABS(EXTRACT(EPOCH FROM (first_seen - %s::timestamptz)) / 3600) <= %s
                ORDER BY nti_score DESC NULLS LAST
                LIMIT 50
                """,
                (occurred_at, TRIGGER_WINDOW_HOURS),
            )
            narr_rows = cursor.fetchall() or []
        except Exception:
            # SQLite: basic proximity check not available without complex math
            narr_rows = []

        for narr_row in narr_rows:
            narr_id, first_seen, nti_score = narr_row[0], narr_row[1], narr_row[2]

            # Compute time delta in hours
            try:
                if hasattr(first_seen, "timestamp") and hasattr(occurred_at, "timestamp"):
                    delta_h = (first_seen.timestamp() - occurred_at.timestamp()) / 3600
                else:
                    delta_h = 0.0
            except Exception:
                delta_h = 0.0

            # Strength: closer in time = stronger signal; pre-positioned = boost
            abs_delta = abs(delta_h)
            time_strength = max(0.1, 1.0 - (abs_delta / TRIGGER_WINDOW_HOURS))
            pre_positioning_boost = 0.3 if delta_h < -6 else 0.0
            strength = min(1.0, time_strength + pre_positioning_boost)

            upsert_relationship(
                cursor,
                from_id=event_id,
                from_type="EVENT",
                to_id=narr_id,
                to_type="NARRATIVE",
                rel_type="TRIGGERS",
                strength=strength,
                source="inference_trigger",
                evidence={
                    "event_type": event_type,
                    "time_delta_hours": round(delta_h, 1),
                    "pre_positioned": delta_h < -6,
                    "location_id": location_id,
                },
            )
            edges_written += 1

    return edges_written


def run_inference(cursor) -> Dict[str, int]:
    """Run all inference passes. Returns counts per pass.

    Call after each pipeline cycle (or on a slower schedule).
    """
    logger.info("Running ontology relationship inference...")
    co_occur      = infer_co_occurrence_edges(cursor)
    originator    = infer_originator_edges(cursor)
    influence     = infer_influence_edges(cursor)
    location      = infer_location_edges(cursor)
    effectiveness = infer_effectiveness_edges(cursor)
    triggers      = infer_trigger_edges(cursor)

    total = co_occur + originator + influence + location + triggers
    summary = {
        "co_occurrence_edges":   co_occur,
        "originator_edges":      originator,
        "influence_edges":       influence,
        "location_edges":        location,
        "effectiveness_updates": effectiveness,
        "trigger_edges":         triggers,
        "total_edges":           total,
        "ran_at":                datetime.now(timezone.utc).isoformat(),
    }
    logger.info(
        "Inference complete — co_occur=%d originator=%d influence=%d location=%d triggers=%d effectiveness=%d",
        co_occur, originator, influence, location, triggers, effectiveness,
    )
    return summary
