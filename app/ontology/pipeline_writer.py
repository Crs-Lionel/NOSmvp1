"""Ontology pipeline writer — persists actors, narratives, campaigns, platforms,
and content objects after each pipeline run.

Called at the end of every narrative pipeline cycle. Translates the pipeline's
transient output (dicts, strings) into persistent, typed ontology objects.

Writes are idempotent — safe to call multiple times for the same narrative.
All DB operations use INSERT ... ON CONFLICT so re-runs only update counters
and timestamps, never create duplicates.

World model objects written here:
  Actor      — via entity_resolver.resolve_actors_batch
  Narrative  — upsert_narrative
  Campaign   — upsert_campaign
  Platform   — upsert_platform_activity
  Content    — upsert_content
  Location   — upsert_location (Phase 4)
  PsychVector— upsert_psych_vector (Phase 4)
  Action     — upsert_action (Phase 5, called from action_writer.py)
  Event      — upsert_event (Phase 7)
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.ontology.entity_resolver import resolve_actors_batch, canonical_id
from app.services.logger import get_logger

logger = get_logger("ontology_writer")


# ── Narrative object upsert ────────────────────────────────────────────────────

def _narrative_id(fingerprint: str) -> str:
    """Stable narrative ID from fingerprint (strips the ||hash suffix if present)."""
    body = fingerprint.split("||")[0].strip() if "||" in fingerprint else fingerprint
    return hashlib.md5(body.encode()).hexdigest()


def upsert_narrative(
    cursor,
    fingerprint: str,
    label: Optional[str],
    risk_level: Optional[str],
    nti_score: Optional[float],
    campaign_id: Optional[str],
    platform_count: int,
    post_count: int,
    actor_ids: List[str],
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Upsert a narrative object. Returns the narrative ID."""
    now = datetime.now(timezone.utc).isoformat()
    narr_id = _narrative_id(fingerprint)
    actor_json = json.dumps(list(set(actor_ids)))
    meta_json = json.dumps(metadata or {})

    cursor.execute(
        """
        INSERT INTO ont_narratives
            (id, fingerprint, label, risk_level, nti_score, campaign_id,
             platform_count, post_count, actor_ids, metadata, first_seen, last_seen, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            label         = COALESCE(EXCLUDED.label,      ont_narratives.label),
            risk_level    = COALESCE(EXCLUDED.risk_level, ont_narratives.risk_level),
            nti_score     = COALESCE(EXCLUDED.nti_score,  ont_narratives.nti_score),
            campaign_id   = COALESCE(EXCLUDED.campaign_id, ont_narratives.campaign_id),
            platform_count = GREATEST(EXCLUDED.platform_count, ont_narratives.platform_count),
            post_count    = EXCLUDED.post_count,
            actor_ids     = (
                SELECT jsonb_agg(DISTINCT elem)
                FROM jsonb_array_elements_text(
                    ont_narratives.actor_ids || EXCLUDED.actor_ids
                ) AS elem
            ),
            last_seen     = EXCLUDED.last_seen,
            updated_at    = EXCLUDED.updated_at
        """,
        (
            narr_id, fingerprint, label, risk_level, nti_score, campaign_id,
            platform_count, post_count, actor_json, meta_json, now, now, now,
        ),
    )
    return narr_id


# ── Relationship upsert ────────────────────────────────────────────────────────

def upsert_relationship(
    cursor,
    from_id: str,
    from_type: str,
    to_id: str,
    to_type: str,
    rel_type: str,
    strength: float = 1.0,
    source: str = "pipeline",
    evidence: Optional[Dict[str, Any]] = None,
) -> None:
    """Upsert a relationship edge. Strength is averaged on conflict."""
    now = datetime.now(timezone.utc).isoformat()
    ev_json = json.dumps(evidence or {})

    cursor.execute(
        """
        INSERT INTO ont_relationships
            (from_id, from_type, to_id, to_type, rel_type, strength, source, evidence,
             observed_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
        ON CONFLICT (from_id, to_id, rel_type, source) DO UPDATE SET
            strength   = (ont_relationships.strength + EXCLUDED.strength) / 2.0,
            evidence   = EXCLUDED.evidence,
            updated_at = EXCLUDED.updated_at
        """,
        (from_id, from_type, to_id, to_type, rel_type,
         round(max(0.0, min(1.0, strength)), 4),
         source, ev_json, now, now),
    )


# ── Main entry point ───────────────────────────────────────────────────────────

def write_cluster_to_ontology(
    cursor,
    *,
    fingerprint: str,
    label: Optional[str],
    risk_level: Optional[str],
    nti_score: Optional[float],
    campaign_id: Optional[str],
    raw_actors: List[str],
    platforms: List[str],
    post_count: int,
    cib_score: Optional[float] = None,
    metadata: Optional[Dict[str, Any]] = None,
    raw_posts: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Write one pipeline cluster to the ontology.

    Args:
        cursor:       Active DB cursor (caller manages transaction).
        fingerprint:  Narrative fingerprint string.
        label:        LLM-assigned narrative label.
        risk_level:   Risk tier (LOW/MEDIUM/HIGH/CRITICAL).
        nti_score:    NTI composite score (0–100).
        campaign_id:  Campaign ID if attributed.
        raw_actors:   Raw actor name strings from actor_detector.
        platforms:    Platform names where this narrative was observed.
        post_count:   Total posts in this cluster.
        cib_score:    CIB coordination score (used for COORDINATES edges).
        metadata:     Any extra metadata to store.
        raw_posts:    Optional list of raw post dicts for Content node creation.

    Returns:
        {narrative_id, actor_ids, relationship_count, platform_ids, campaign_written}
    """
    # ── Resolve all actors ────────────────────────────────────────────────────
    platform_hint = platforms[0] if platforms else None
    resolved = resolve_actors_batch(raw_actors, cursor, platform=platform_hint)
    actor_ids = [aid for aid, _ in resolved]

    # ── Upsert narrative object ───────────────────────────────────────────────
    narr_id = upsert_narrative(
        cursor,
        fingerprint=fingerprint,
        label=label,
        risk_level=risk_level,
        nti_score=nti_score,
        campaign_id=campaign_id,
        platform_count=len(set(platforms)),
        post_count=post_count,
        actor_ids=actor_ids,
        metadata=metadata,
    )

    rel_count = 0

    # ── Upsert Platform objects + SPREADS_ON edges ────────────────────────────
    platform_ids: List[str] = []
    for platform_name in set(platforms):
        if not platform_name:
            continue
        pid = upsert_platform_activity(cursor, platform_name, narr_id, post_count=1)
        if pid:
            platform_ids.append(pid)
            upsert_relationship(
                cursor,
                from_id=narr_id,
                from_type="NARRATIVE",
                to_id=pid,
                to_type="PLATFORM",
                rel_type="SPREADS_ON",
                strength=min(1.0, (nti_score or 0) / 100.0) if nti_score else 0.3,
                source="pipeline_writer",
                evidence={"post_count": post_count},
            )
            rel_count += 1

    # ── Upsert Campaign object + BELONGS_TO edge ──────────────────────────────
    campaign_written = False
    if campaign_id:
        upsert_campaign(
            cursor,
            campaign_id=campaign_id,
            narrative_id=narr_id,
            actor_ids=actor_ids,
            platforms=list(set(platforms)),
            threat_level=risk_level,
            severity_score=nti_score,
            evidence={"cib_score": cib_score, "fingerprint": fingerprint},
        )
        upsert_relationship(
            cursor,
            from_id=narr_id,
            from_type="NARRATIVE",
            to_id=campaign_id,
            to_type="CAMPAIGN",
            rel_type="BELONGS_TO",
            strength=1.0,
            source="campaign_tracker",
        )
        rel_count += 1
        campaign_written = True

    # ── Upsert Content objects (sample from raw_posts) ────────────────────────
    if raw_posts:
        # Only write up to 20 representative content objects per cluster
        # to avoid ontology bloat; the full corpus stays in narrative_events.
        for post in raw_posts[:20]:
            content = post.get("content") or post.get("title") or ""
            if not content:
                continue
            # Use first 256 chars as preview + full content as hash basis
            preview = content[:256]
            content_hash = hashlib.md5(content.encode()).hexdigest()
            platform_name = post.get("platform") or (platforms[0] if platforms else "unknown")
            try:
                upsert_content(
                    cursor,
                    content_hash=content_hash,
                    platform_name=platform_name,
                    narrative_id=narr_id,
                    content_preview=preview,
                    fingerprint=fingerprint,
                    source_event_id=str(post.get("event_id") or ""),
                    sentiment=post.get("sentiment"),
                    created_at=str(post.get("created_at") or ""),
                )
            except Exception as _ce:
                logger.debug("Content upsert skipped: %s", _ce)

    # ── Actor → AMPLIFIES → Narrative ────────────────────────────────────────
    for actor_id, actor_canonical in resolved:
        strength = min(1.0, (nti_score or 0) / 100.0) if nti_score else 0.5
        upsert_relationship(
            cursor,
            from_id=actor_id,
            from_type="ACTOR",
            to_id=narr_id,
            to_type="NARRATIVE",
            rel_type="AMPLIFIES",
            strength=strength,
            source="pipeline_writer",
            evidence={"narrative_label": label, "risk_level": risk_level},
        )
        rel_count += 1

    # ── Actor → COORDINATES → Actor (CIB signal) ─────────────────────────────
    if cib_score and cib_score >= 0.4 and len(actor_ids) >= 2:
        for i, aid_a in enumerate(actor_ids):
            for aid_b in actor_ids[i + 1:]:
                upsert_relationship(
                    cursor,
                    from_id=aid_a,
                    from_type="ACTOR",
                    to_id=aid_b,
                    to_type="ACTOR",
                    rel_type="COORDINATES",
                    strength=cib_score,
                    source="cib_detector",
                    evidence={"cib_score": cib_score},
                )
                rel_count += 1

    # ── Phase 4: Location + PsychVector nodes ────────────────────────────────
    location_ids: List[str] = []
    psych_ids: List[str] = []

    location_names: List[str] = metadata.get("locations", []) if metadata else []
    psych_vector_types: List[str] = metadata.get("psychological_vectors", []) if metadata else []

    for loc_name in location_names:
        if not loc_name:
            continue
        loc_id = upsert_location(cursor, loc_name)
        if loc_id:
            location_ids.append(loc_id)
            upsert_relationship(
                cursor,
                from_id=narr_id,
                from_type="NARRATIVE",
                to_id=loc_id,
                to_type="LOCATION",
                rel_type="OBSERVED_IN",
                strength=min(1.0, (nti_score or 0) / 100.0) if nti_score else 0.3,
                source="pipeline_writer",
                evidence={"post_count": post_count},
            )
            rel_count += 1

    for vec_type in psych_vector_types:
        if not vec_type:
            continue
        vec_id = upsert_psych_vector(cursor, vec_type.upper())
        if vec_id:
            psych_ids.append(vec_id)
            upsert_relationship(
                cursor,
                from_id=narr_id,
                from_type="NARRATIVE",
                to_id=vec_id,
                to_type="PSYCH_VECTOR",
                rel_type="EVOKES",
                strength=min(1.0, (nti_score or 0) / 100.0) if nti_score else 0.5,
                source="pipeline_writer",
                evidence={"vector_type": vec_type},
            )
            rel_count += 1

    logger.debug(
        "Ontology write: narrative=%s actors=%d platforms=%d locs=%d psych=%d rels=%d campaign=%s",
        narr_id[:8], len(actor_ids), len(platform_ids), len(location_ids), len(psych_ids), rel_count, campaign_written,
    )

    return {
        "narrative_id": narr_id,
        "actor_ids": actor_ids,
        "platform_ids": platform_ids,
        "location_ids": location_ids,
        "psych_vector_ids": psych_ids,
        "campaign_written": campaign_written,
        "relationship_count": rel_count,
    }


# ── Campaign object upsert ─────────────────────────────────────────────────────

def upsert_campaign(
    cursor,
    campaign_id: str,
    narrative_id: str,
    actor_ids: List[str],
    platforms: List[str],
    threat_level: Optional[str] = None,
    severity_score: Optional[float] = None,
    evidence: Optional[Dict[str, Any]] = None,
) -> None:
    """Upsert a Campaign object and link it to the current narrative.

    Increments narrative_count, merges actor_ids and platforms idempotently.
    """
    now = datetime.now(timezone.utc).isoformat()
    actor_json = json.dumps(list(set(actor_ids)))
    platform_json = json.dumps(list(set(platforms)))
    ev_json = json.dumps(evidence or {})

    try:
        cursor.execute(
            """
            INSERT INTO ont_campaigns
                (id, threat_level, severity_score, narrative_count,
                 actor_ids, platforms, evidence, status, first_seen, last_seen, updated_at)
            VALUES (%s, %s, %s, 1, %s::jsonb, %s::jsonb, %s::jsonb, 'ACTIVE', %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                narrative_count = ont_campaigns.narrative_count + 1,
                threat_level    = COALESCE(EXCLUDED.threat_level, ont_campaigns.threat_level),
                severity_score  = GREATEST(COALESCE(EXCLUDED.severity_score, 0),
                                           COALESCE(ont_campaigns.severity_score, 0)),
                actor_ids       = (
                    SELECT jsonb_agg(DISTINCT elem)
                    FROM jsonb_array_elements_text(
                        ont_campaigns.actor_ids || EXCLUDED.actor_ids
                    ) AS elem
                ),
                platforms       = (
                    SELECT jsonb_agg(DISTINCT elem)
                    FROM jsonb_array_elements_text(
                        ont_campaigns.platforms || EXCLUDED.platforms
                    ) AS elem
                ),
                evidence        = EXCLUDED.evidence,
                last_seen       = EXCLUDED.last_seen,
                updated_at      = EXCLUDED.updated_at
            """,
            (campaign_id, threat_level, severity_score,
             actor_json, platform_json, ev_json, now, now, now),
        )
    except Exception as exc:
        logger.debug("Campaign upsert failed (Postgres path): %s", exc)
        # SQLite fallback
        try:
            cursor.execute(
                """
                INSERT OR IGNORE INTO ont_campaigns
                    (id, threat_level, severity_score, narrative_count,
                     actor_ids, platforms, evidence, status, first_seen, last_seen, updated_at)
                VALUES (?, ?, ?, 1, ?, ?, ?, 'ACTIVE', ?, ?, ?)
                """,
                (campaign_id, threat_level, severity_score,
                 actor_json, platform_json, ev_json, now, now, now),
            )
            cursor.execute(
                """
                UPDATE ont_campaigns
                SET narrative_count = narrative_count + 1,
                    last_seen = ?,
                    updated_at = ?
                WHERE id = ? AND first_seen != ?
                """,
                (now, now, campaign_id, now),
            )
        except Exception as exc2:
            logger.debug("Campaign upsert SQLite fallback failed: %s", exc2)


# ── Platform activity upsert ───────────────────────────────────────────────────

def upsert_platform_activity(
    cursor,
    platform_name: str,
    narrative_id: str,
    post_count: int = 1,
) -> Optional[str]:
    """Record that a narrative was observed on a platform. Returns platform_id."""
    import hashlib as _hashlib
    platform_id = _hashlib.md5(platform_name.lower().encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    try:
        cursor.execute(
            """
            INSERT INTO ont_platforms
                (id, name, narrative_count, post_count, first_seen, last_seen, updated_at)
            VALUES (%s, %s, 1, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                narrative_count = ont_platforms.narrative_count + 1,
                post_count      = ont_platforms.post_count + EXCLUDED.post_count,
                last_seen       = EXCLUDED.last_seen,
                updated_at      = EXCLUDED.updated_at
            """,
            (platform_id, platform_name, post_count, now, now, now),
        )
    except Exception as exc:
        logger.debug("Platform upsert Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                "INSERT OR IGNORE INTO ont_platforms (id, name, narrative_count, post_count, first_seen, last_seen, updated_at) VALUES (?,?,1,?,?,?,?)",
                (platform_id, platform_name, post_count, now, now, now),
            )
            cursor.execute(
                "UPDATE ont_platforms SET narrative_count=narrative_count+1, post_count=post_count+?, last_seen=?, updated_at=? WHERE id=? AND first_seen != ?",
                (post_count, now, now, platform_id, now),
            )
        except Exception as exc2:
            logger.debug("Platform upsert SQLite fallback failed: %s", exc2)
            return None

    return platform_id


# ── Content object upsert ──────────────────────────────────────────────────────

def upsert_content(
    cursor,
    *,
    content_hash: str,
    platform_name: str,
    narrative_id: str,
    actor_id: Optional[str] = None,
    content_preview: Optional[str] = None,
    fingerprint: Optional[str] = None,
    source_event_id: Optional[str] = None,
    reach_estimate: int = 0,
    sentiment: Optional[str] = None,
    created_at: Optional[str] = None,
) -> str:
    """Upsert a Content object (individual post) into the ontology.

    Returns the content_id.
    """
    import hashlib as _hashlib
    platform_id = _hashlib.md5(platform_name.lower().encode()).hexdigest()
    content_id = _hashlib.md5(content_hash.encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    try:
        cursor.execute(
            """
            INSERT INTO ont_content
                (id, source_event_id, content_type, platform_id, narrative_id,
                 actor_id, content_preview, fingerprint, reach_estimate,
                 sentiment, created_at, collected_at, updated_at)
            VALUES (%s, %s, 'POST', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                reach_estimate  = GREATEST(EXCLUDED.reach_estimate, ont_content.reach_estimate),
                narrative_id    = COALESCE(EXCLUDED.narrative_id, ont_content.narrative_id),
                updated_at      = EXCLUDED.updated_at
            """,
            (content_id, source_event_id, platform_id, narrative_id,
             actor_id, content_preview, fingerprint, reach_estimate,
             sentiment, created_at or now, now, now),
        )
    except Exception as exc:
        logger.debug("Content upsert Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                """
                INSERT OR IGNORE INTO ont_content
                    (id, source_event_id, content_type, platform_id, narrative_id,
                     actor_id, content_preview, fingerprint, reach_estimate,
                     sentiment, created_at, collected_at, updated_at)
                VALUES (?,?,'POST',?,?,?,?,?,?,?,?,?,?)
                """,
                (content_id, source_event_id, platform_id, narrative_id,
                 actor_id, content_preview, fingerprint, reach_estimate,
                 sentiment, created_at or now, now, now),
            )
        except Exception as exc2:
            logger.debug("Content upsert SQLite fallback failed: %s", exc2)

    return content_id


# ── Phase 4: Location object upsert ───────────────────────────────────────────

def upsert_location(
    cursor,
    name: str,
    country_code: Optional[str] = None,
    region: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> Optional[str]:
    """Upsert a Location object. Returns location_id."""
    import hashlib as _hashlib
    loc_id = _hashlib.md5(name.lower().strip().encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    try:
        cursor.execute(
            """
            INSERT INTO ont_locations
                (id, name, country_code, region, lat, lon, narrative_count, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, 1, %s)
            ON CONFLICT (id) DO UPDATE SET
                narrative_count = ont_locations.narrative_count + 1,
                updated_at      = EXCLUDED.updated_at
            """,
            (loc_id, name, country_code, region, lat, lon, now),
        )
    except Exception as exc:
        logger.debug("Location upsert Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                "INSERT OR IGNORE INTO ont_locations (id, name, country_code, region, lat, lon, narrative_count, updated_at) VALUES (?,?,?,?,?,?,1,?)",
                (loc_id, name, country_code, region, lat, lon, now),
            )
            cursor.execute(
                "UPDATE ont_locations SET narrative_count = narrative_count + 1, updated_at = ? WHERE id = ? AND narrative_count > 0",
                (now, loc_id),
            )
        except Exception as exc2:
            logger.debug("Location upsert SQLite fallback failed: %s", exc2)
            return None
    return loc_id


# ── Phase 4: PsychVector object upsert ────────────────────────────────────────

def upsert_psych_vector(cursor, vector_type: str) -> Optional[str]:
    """Upsert a psychological vector node. Returns psych_vector_id."""
    import hashlib as _hashlib
    vec_id = _hashlib.md5(vector_type.upper().encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    label = vector_type.capitalize()

    try:
        cursor.execute(
            """
            INSERT INTO ont_psych_vectors
                (id, vector_type, label, narrative_count, updated_at)
            VALUES (%s, %s, %s, 1, %s)
            ON CONFLICT (id) DO UPDATE SET
                narrative_count = ont_psych_vectors.narrative_count + 1,
                updated_at      = EXCLUDED.updated_at
            """,
            (vec_id, vector_type.upper(), label, now),
        )
    except Exception as exc:
        logger.debug("PsychVector upsert Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                "INSERT OR IGNORE INTO ont_psych_vectors (id, vector_type, label, narrative_count, updated_at) VALUES (?,?,?,1,?)",
                (vec_id, vector_type.upper(), label, now),
            )
            cursor.execute(
                "UPDATE ont_psych_vectors SET narrative_count = narrative_count + 1, updated_at = ? WHERE id = ?",
                (now, vec_id),
            )
        except Exception as exc2:
            logger.debug("PsychVector upsert SQLite fallback failed: %s", exc2)
            return None
    return vec_id


# ── Phase 7: Event object upsert ──────────────────────────────────────────────

def upsert_event(
    cursor,
    *,
    event_id: str,
    event_type: str,
    title: str,
    description: Optional[str] = None,
    location_id: Optional[str] = None,
    occurred_at: Optional[str] = None,
    source_url: Optional[str] = None,
    source: str = "gdelt",
    confidence: float = 1.0,
    gdelt_event_code: Optional[str] = None,
) -> str:
    """Upsert a real-world Event object. Returns event_id."""
    now = datetime.now(timezone.utc).isoformat()

    try:
        cursor.execute(
            """
            INSERT INTO ont_events
                (id, event_type, title, description, location_id, occurred_at,
                 source_url, source, confidence, gdelt_event_code, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                title      = COALESCE(EXCLUDED.title, ont_events.title),
                updated_at = EXCLUDED.updated_at
            """,
            (event_id, event_type.upper(), title, description, location_id,
             occurred_at, source_url, source, confidence, gdelt_event_code, now),
        )
    except Exception as exc:
        logger.debug("Event upsert Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                """
                INSERT OR IGNORE INTO ont_events
                    (id, event_type, title, description, location_id, occurred_at,
                     source_url, source, confidence, gdelt_event_code, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (event_id, event_type.upper(), title, description, location_id,
                 occurred_at, source_url, source, confidence, gdelt_event_code, now),
            )
        except Exception as exc2:
            logger.debug("Event upsert SQLite fallback failed: %s", exc2)

    return event_id
