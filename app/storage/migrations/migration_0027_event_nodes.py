"""Migration 0027 — Event nodes + TRIGGERS edges.

Models real-world triggering events (elections, conflicts, policy decisions,
disasters) as first-class ontology objects.

New table:
  ont_events — Real-world event objects

New relationship type:
  TRIGGERS  (Event → Narrative) — real-world event preceded/caused this narrative

The TRIGGERS edge is the most powerful signal for detecting pre-planned
campaigns: when a narrative appears BEFORE the event it claims to describe,
that's coordinated pre-positioning — the strongest indicator of a planned
information operation.

Design:
  - Events sourced from GDELT event database + manual analyst entry
  - Temporal correlation: pipeline checks if a narrative spike follows an event
    within a configurable time window (default: ±72h)
  - Evidence on TRIGGERS edge records time_delta_hours between event and spike
"""

from __future__ import annotations


def apply(cursor) -> None:
    """Apply migration 0027 — idempotent, safe to re-run."""

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_events (
            id              TEXT        PRIMARY KEY,
            -- ELECTION / CONFLICT / POLICY / DISASTER / PROTEST / DIPLOMATIC / OTHER
            event_type      TEXT        NOT NULL    DEFAULT 'OTHER',
            title           TEXT        NOT NULL,
            description     TEXT,
            -- Link to ont_locations for geospatial context
            location_id     TEXT,
            -- When the real-world event occurred
            occurred_at     TIMESTAMP WITH TIME ZONE,
            -- Source URL (GDELT, news article, manual entry)
            source_url      TEXT,
            -- Source system: gdelt / analyst / pipeline
            source          TEXT        DEFAULT 'gdelt',
            -- Confidence that this event is correctly classified (0.0–1.0)
            confidence      REAL        DEFAULT 1.0,
            -- GDELT event code for structured events
            gdelt_event_code TEXT,
            created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Indexes for temporal and geospatial queries
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_events_occurred_at
        ON ont_events (occurred_at)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_events_location
        ON ont_events (location_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_events_type
        ON ont_events (event_type)
    """)
