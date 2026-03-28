"""Migration 0018 — Actor Registry.

Two tables:

1. actor_identities
   Persistent actor record. One row per unique real-world actor (person, org,
   state entity). Actors are deduplicated across platforms by normalised name.
   Tracks total narrative appearances, CIB involvement, and computed risk score.

2. actor_narrative_links
   Many-to-many join: which actors appeared in which generated_narratives run.
   Enables history queries ("all narratives actor X appeared in") and cross-run
   CIB persistence detection.
"""


def apply(cursor) -> None:
    # ── 1. Actor identities ───────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS actor_identities (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_name  TEXT    NOT NULL UNIQUE,   -- normalised deduplicated name
            aliases         TEXT    DEFAULT '[]',      -- JSON list of raw name variants
            platforms       TEXT    DEFAULT '[]',      -- JSON list of platforms seen on
            first_seen      TEXT    NOT NULL,
            last_seen       TEXT    NOT NULL,
            narrative_count INTEGER NOT NULL DEFAULT 0,
            cib_count       INTEGER NOT NULL DEFAULT 0, -- times flagged in CIB events
            risk_score      REAL    NOT NULL DEFAULT 0.0,
            risk_tier       TEXT    NOT NULL DEFAULT 'LOW',  -- LOW/MEDIUM/HIGH/CRITICAL
            notes           TEXT    DEFAULT ''
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_actor_identities_canonical "
        "ON actor_identities (canonical_name)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_actor_identities_risk "
        "ON actor_identities (risk_score DESC)"
    )

    # ── 2. Actor ↔ Narrative links ────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS actor_narrative_links (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_id        INTEGER NOT NULL REFERENCES actor_identities(id),
            narrative_id    INTEGER NOT NULL,   -- FK to generated_narratives.id
            raw_name        TEXT    NOT NULL,   -- original extracted name
            narrative_risk  TEXT    DEFAULT 'LOW',
            created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_actor_narrative_actor "
        "ON actor_narrative_links (actor_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_actor_narrative_narrative "
        "ON actor_narrative_links (narrative_id)"
    )
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_actor_narrative_unique "
        "ON actor_narrative_links (actor_id, narrative_id)"
    )
