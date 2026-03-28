"""Migration 0019 — Narrative Lifecycle & Analyst Briefs.

Changes:
1. Add lifecycle_state + lifecycle_updated_at columns to generated_narratives
   State machine: EMERGING → GROWING → PEAK → DECLINING → DORMANT

2. lifecycle_transitions
   Immutable log of every state change — who/what triggered it, when.

3. analyst_briefs
   Stores generated analyst brief JSON per narrative.
   One brief per pipeline run (multiple versions allowed, latest is canonical).
"""


def apply(cursor) -> None:
    # ── 1. Lifecycle columns on generated_narratives ─────────────────────────
    # SQLite doesn't support ADD COLUMN IF NOT EXISTS in older versions,
    # so we guard with a try/except in the runner.  Use OR IGNORE-safe DDL.
    for col_ddl in [
        "ALTER TABLE generated_narratives ADD COLUMN lifecycle_state TEXT NOT NULL DEFAULT 'EMERGING'",
        "ALTER TABLE generated_narratives ADD COLUMN lifecycle_updated_at TEXT",
    ]:
        try:
            cursor.execute(col_ddl)
        except Exception:
            pass   # column already exists

    # ── 2. Lifecycle transitions log ─────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS lifecycle_transitions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    INTEGER NOT NULL,
            from_state      TEXT    NOT NULL,
            to_state        TEXT    NOT NULL,
            trigger         TEXT    NOT NULL,   -- e.g. 'velocity_spike', 'decay', 'pipeline'
            velocity        REAL,
            post_count      INTEGER,
            nti_score       REAL,
            created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_lifecycle_narrative "
        "ON lifecycle_transitions (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_lifecycle_created "
        "ON lifecycle_transitions (created_at)"
    )

    # ── 3. Analyst briefs ─────────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS analyst_briefs (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    INTEGER NOT NULL,
            brief_json      TEXT    NOT NULL,   -- full brief as JSON
            version         INTEGER NOT NULL DEFAULT 1,
            generated_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_briefs_narrative "
        "ON analyst_briefs (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_briefs_generated "
        "ON analyst_briefs (generated_at DESC)"
    )
