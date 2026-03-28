"""Migration 0019 — Ontology v2: Campaign, Platform, and Content nodes.

Extends the ontology world model from 2 typed objects (Actor, Narrative)
to 5, enabling the full relationship vocabulary needed for Palantir-grade
graph intelligence.

New tables:
  ont_campaigns   — Campaign objects (previously only referenced by ID string)
  ont_platforms   — Platform objects (Twitter, Reddit, etc. as first-class nodes)
  ont_content     — Content objects (individual posts/articles as graph nodes)

Design principles applied:
  - Ontology-first design: world model defined before schema
  - Schema evolution flexibility: additive-only, no existing tables touched
  - Idempotent processing: CREATE TABLE IF NOT EXISTS throughout
  - Graph-based intelligence modeling: all tables link back to ont_relationships
"""

from __future__ import annotations


def apply(cursor) -> None:
    """Apply migration 0019 — idempotent, safe to re-run."""

    # ── Campaign objects ──────────────────────────────────────────────────────
    # Campaigns are coordinated multi-narrative operations by one or more actors.
    # Previously they existed only as an ID string in ont_narratives.actor_ids.
    # Promoted to full objects so we can score campaign severity and query
    # all narratives, actors, and platforms involved in a single campaign.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_campaigns (
            id              TEXT        PRIMARY KEY,
            name            TEXT,
            description     TEXT,
            threat_level    TEXT        DEFAULT 'UNKNOWN',
            -- Composite severity: 0–100, same scale as NTI
            severity_score  REAL        DEFAULT 0.0,
            -- Number of narratives attributed to this campaign
            narrative_count INTEGER     DEFAULT 0,
            -- Distinct actors observed across all campaign narratives
            actor_ids       TEXT        DEFAULT '[]',   -- JSON array
            -- Platforms where campaign content has been observed
            platforms       TEXT        DEFAULT '[]',   -- JSON array
            -- Evidence bag: CIB scores, coordination signals, fingerprint hashes
            evidence        TEXT        DEFAULT '{}',   -- JSON object
            -- Lifecycle: ACTIVE | DORMANT | CONCLUDED
            status          TEXT        DEFAULT 'ACTIVE',
            first_seen      TIMESTAMP   WITH TIME ZONE,
            last_seen       TIMESTAMP   WITH TIME ZONE,
            updated_at      TIMESTAMP   WITH TIME ZONE
        )
    """)

    # ── Platform objects ──────────────────────────────────────────────────────
    # Platforms are now first-class ontology objects, not just string properties.
    # This enables:
    #   - SPREADS_ON (Narrative → Platform) edges
    #   - Platform-level risk scoring (e.g. 4chan scores higher than LinkedIn)
    #   - Cross-platform penetration queries via graph traversal
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_platforms (
            id              TEXT        PRIMARY KEY,   -- MD5(name.lower())
            name            TEXT        UNIQUE NOT NULL,
            platform_type   TEXT        DEFAULT 'SOCIAL',
            -- SOCIAL | NEWS | IMAGEBOARD | MESSAGING | BLOG | VIDEO | OTHER
            -- Baseline risk weight: higher for platforms known to host disinfo
            risk_weight     REAL        DEFAULT 0.5,
            -- Number of distinct narratives observed on this platform
            narrative_count INTEGER     DEFAULT 0,
            -- Total posts/articles indexed from this platform
            post_count      INTEGER     DEFAULT 0,
            -- Whether this platform is currently being actively monitored
            active          BOOLEAN     DEFAULT TRUE,
            metadata        TEXT        DEFAULT '{}',  -- JSON object
            first_seen      TIMESTAMP   WITH TIME ZONE,
            last_seen       TIMESTAMP   WITH TIME ZONE,
            updated_at      TIMESTAMP   WITH TIME ZONE
        )
    """)

    # ── Content objects ───────────────────────────────────────────────────────
    # Individual posts/articles as typed graph nodes. This bridges raw events
    # (narrative_events table, ephemeral) and the permanent ontology graph.
    # Enables: EXPRESSES (Content → Narrative) edges, content-level provenance,
    # and memetic fingerprint tracking across the graph.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_content (
            id              TEXT        PRIMARY KEY,   -- MD5(source_url or content hash)
            -- Original event ID in narrative_events (lineage anchor)
            source_event_id TEXT,
            content_type    TEXT        DEFAULT 'POST',
            -- POST | ARTICLE | VIDEO | IMAGE | THREAD | REPLY
            platform_id     TEXT        REFERENCES ont_platforms(id),
            -- Narrative this content expresses (FK to ont_narratives)
            narrative_id    TEXT,
            -- Actor who created/posted this content (FK to ont_actors)
            actor_id        TEXT,
            -- URL or identifier (for dedup and provenance)
            source_url      TEXT,
            -- Truncated content for display (not full text — that stays in events)
            content_preview TEXT,
            -- Semantic fingerprint hash (links to narrative cluster)
            fingerprint     TEXT,
            -- Engagement signals (reach proxy)
            reach_estimate  INTEGER     DEFAULT 0,
            -- NLP-derived signals stored here to avoid re-computation
            sentiment       TEXT,
            detected_lang   TEXT,
            -- Data lineage: schema version + collection step
            lineage         TEXT        DEFAULT '{}',  -- JSON object
            created_at      TIMESTAMP   WITH TIME ZONE,
            collected_at    TIMESTAMP   WITH TIME ZONE,
            updated_at      TIMESTAMP   WITH TIME ZONE
        )
    """)

    # ── Indexes ───────────────────────────────────────────────────────────────
    # All indexes are partial or filtered where possible to stay lean.
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_campaigns_status
            ON ont_campaigns(status, severity_score DESC)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_campaigns_last_seen
            ON ont_campaigns(last_seen DESC)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_platforms_name
            ON ont_platforms(name)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_content_narrative
            ON ont_content(narrative_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_content_platform
            ON ont_content(platform_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_content_actor
            ON ont_content(actor_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_content_fingerprint
            ON ont_content(fingerprint)
    """)

    # ── Seed known platforms with risk weights ────────────────────────────────
    # These are inserted once; subsequent pipeline runs update counts via upsert.
    # Risk weights reflect empirical disinfo prevalence (not political judgment).
    _seed_platforms(cursor)


def _seed_platforms(cursor) -> None:
    """Pre-populate known platform objects with baseline risk weights."""
    import hashlib
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()

    platforms = [
        # name,           type,          risk_weight
        ("twitter",       "SOCIAL",      0.60),
        ("reddit",        "SOCIAL",      0.50),
        ("telegram",      "MESSAGING",   0.75),
        ("youtube",       "VIDEO",       0.55),
        ("instagram",     "SOCIAL",      0.50),
        ("tiktok",        "VIDEO",       0.60),
        ("4chan",          "IMAGEBOARD",  0.90),
        ("bluesky",       "SOCIAL",      0.40),
        ("mastodon",      "SOCIAL",      0.40),
        ("facebook",      "SOCIAL",      0.65),
        ("whatsapp",      "MESSAGING",   0.70),
        ("hackernews",    "BLOG",        0.25),
        ("rss",           "NEWS",        0.35),
        ("google_news",   "NEWS",        0.20),
        ("gdelt",         "NEWS",        0.30),
        ("commoncrawl",   "OTHER",       0.45),
        ("wayback",       "OTHER",       0.30),
        ("pastebin",      "OTHER",       0.80),
        ("darkweb",       "OTHER",       0.95),
    ]

    for name, ptype, risk_weight in platforms:
        pid = hashlib.md5(name.lower().encode()).hexdigest()
        try:
            cursor.execute(
                """
                INSERT INTO ont_platforms
                    (id, name, platform_type, risk_weight, first_seen, last_seen, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (pid, name, ptype, risk_weight, now, now, now),
            )
        except Exception:
            # SQLite fallback (no ON CONFLICT ... DO NOTHING needs different syntax)
            try:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO ont_platforms
                        (id, name, platform_type, risk_weight, first_seen, last_seen, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (pid, name, ptype, risk_weight, now, now, now),
                )
            except Exception:
                pass
