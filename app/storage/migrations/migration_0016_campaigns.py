"""Migration 0016 — Campaign attribution schema.

Adds the campaign_profiles table used by campaign_tracker.py.

Each row represents one detected campaign — a group of narratives
sharing a fingerprint theme, attributed to an actor cluster, with
lifecycle status and a predicted next activity peak.
"""


def apply(cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS campaign_profiles (
            campaign_id             TEXT    PRIMARY KEY,
            title                   TEXT    NOT NULL DEFAULT '',
            status                  TEXT    NOT NULL DEFAULT 'EMERGING',
            risk_score              REAL    NOT NULL DEFAULT 0.0,
            risk_tier               TEXT    NOT NULL DEFAULT 'LOW',
            narrative_count         INTEGER NOT NULL DEFAULT 1,
            actor_fingerprint       TEXT    DEFAULT '',
            top_actors              TEXT    DEFAULT '[]',   -- JSON list
            platforms               TEXT    DEFAULT '[]',   -- JSON list
            first_seen              TEXT    NOT NULL,
            last_seen               TEXT    NOT NULL,
            run_intervals_hours     TEXT    DEFAULT '[]',   -- JSON list of floats
            predicted_next_peak     TEXT,                   -- ISO datetime or NULL
            attribution             TEXT    DEFAULT '',
            updated_at              TEXT    NOT NULL
        )
        """
    )

    # Index for dashboard queries (active/emerging campaigns, sorted by risk)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_campaign_status "
        "ON campaign_profiles (status)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_campaign_risk "
        "ON campaign_profiles (risk_score DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_campaign_last_seen "
        "ON campaign_profiles (last_seen DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_campaign_tier "
        "ON campaign_profiles (risk_tier)"
    )

    # Link narratives to campaigns (optional enrichment column)
    try:
        cursor.execute(
            "ALTER TABLE narrative_records ADD COLUMN campaign_id TEXT DEFAULT NULL"
        )
    except Exception:
        pass  # column already exists

    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_narrative_campaign "
            "ON narrative_records (campaign_id) WHERE campaign_id IS NOT NULL"
        )
    except Exception:
        pass
