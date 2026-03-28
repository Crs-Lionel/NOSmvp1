"""Migration 0011 — ontology entity tables.

Creates:
  entities           — canonical entity registry (one row per unique entity)
  entity_mentions    — links events to entities with context snippets

These tables power the Ontology layer: every ingested event is scanned for
named entities (PERSON, ORG, GPE, LOC, EVENT) and those entities are stored
here so analysts can query "show me all narratives involving entity X".
"""


def apply(cursor) -> None:
    # --- entities ---------------------------------------------------------
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS entities (
            id              TEXT PRIMARY KEY,
            name            TEXT NOT NULL,
            name_normalized TEXT NOT NULL,
            entity_type     TEXT NOT NULL,
            first_seen      TEXT,
            last_seen       TEXT,
            mention_count   INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_entities_type ON entities (entity_type)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_entities_name ON entities (name_normalized)"
    )

    # --- entity_mentions --------------------------------------------------
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS entity_mentions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id    TEXT    NOT NULL,
            entity_id   TEXT    NOT NULL,
            context     TEXT,
            created_at  TEXT    NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_entity_mentions_event ON entity_mentions (event_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_entity_mentions_entity ON entity_mentions (entity_id)"
    )
