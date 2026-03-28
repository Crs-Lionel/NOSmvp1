"""Migration 0014 — Source reliability tracking + data lineage + CIB scoring.

Adds three capabilities:

1. source_reliability table
   Tracks per-source accuracy over time. Reliability score is updated each
   time a narrative from that source gets corroborated or contradicted by
   other sources.

2. lineage column on narrative_events
   JSON blob capturing full data provenance: source_url, collected_at,
   pipeline_steps, model_version, embedding_model. Required for audit,
   reproducibility, and debugging wrong labels.

3. cib_score + cib_flag columns on narrative_events
   CIB = Coordinated Inauthentic Behavior score. High values indicate
   the event is part of a coordinated amplification campaign (same narrative
   posted by multiple accounts across platforms within a short window).
"""


def apply(cursor) -> None:
    # ── 1. Source reliability table ───────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS source_reliability (
            source              TEXT    PRIMARY KEY,
            total_published     INTEGER NOT NULL DEFAULT 0,
            corroborated        INTEGER NOT NULL DEFAULT 0,
            contradicted        INTEGER NOT NULL DEFAULT 0,
            reliability_score   REAL    NOT NULL DEFAULT 0.5,
            reliability_tier    TEXT    NOT NULL DEFAULT 'UNKNOWN',
            avg_amplification   REAL,
            updated_at          TEXT    NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_source_reliability_tier "
        "ON source_reliability (reliability_tier)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_source_reliability_score "
        "ON source_reliability (reliability_score)"
    )

    # ── 2. Lineage column on narrative_events ─────────────────────────────────
    try:
        cursor.execute(
            "ALTER TABLE narrative_events ADD COLUMN lineage TEXT DEFAULT NULL"
        )
    except Exception:
        pass  # column already exists (idempotent)

    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_narrative_events_lineage "
            "ON narrative_events (source) WHERE lineage IS NOT NULL"
        )
    except Exception:
        pass

    # ── 3. CIB score + flag on narrative_events ───────────────────────────────
    try:
        cursor.execute(
            "ALTER TABLE narrative_events ADD COLUMN cib_score REAL DEFAULT NULL"
        )
    except Exception:
        pass

    try:
        cursor.execute(
            "ALTER TABLE narrative_events ADD COLUMN cib_flag INTEGER DEFAULT 0"
        )
    except Exception:
        pass

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_narrative_events_cib "
        "ON narrative_events (cib_flag) WHERE cib_flag = 1"
    )
