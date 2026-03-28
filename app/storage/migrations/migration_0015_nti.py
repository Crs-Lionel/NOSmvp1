"""Migration 0015 — Narrative Threat Index (NTI) schema.

Three tables:

1. nti_weight_sets
   Versioned weight configurations. Only one can be active at a time.
   Every NTI score references the weight set that produced it.

2. nti_scores
   Immutable audit log of every NTI computation. One row per pipeline run
   per narrative. Enables score replay, trend analysis, and calibration.

3. nti_analyst_feedback
   Analyst override records. When an analyst marks a score as wrong,
   that observation feeds the calibration loop in nti_calibration.py.
"""


def apply(cursor) -> None:
    # ── 1. Weight sets ─────────────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS nti_weight_sets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    UNIQUE NOT NULL,
            weights     TEXT    NOT NULL,       -- JSON {signal: weight}
            notes       TEXT    DEFAULT '',
            active      INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT    NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_weight_sets_active "
        "ON nti_weight_sets (active)"
    )

    # ── 2. NTI scores ──────────────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS nti_scores (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    TEXT    NOT NULL,
            nti_score       REAL    NOT NULL,
            confidence      REAL    NOT NULL,
            tier            TEXT    NOT NULL,       -- LOW/MEDIUM/HIGH/CRITICAL
            drivers         TEXT    NOT NULL,       -- JSON list of NTIDriver dicts
            missing_signals TEXT    DEFAULT '[]',   -- JSON list of signal names
            weight_set_name TEXT    NOT NULL,
            computed_at     TEXT    NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_scores_narrative "
        "ON nti_scores (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_scores_tier "
        "ON nti_scores (tier)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_scores_computed_at "
        "ON nti_scores (computed_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_scores_score "
        "ON nti_scores (nti_score DESC)"
    )

    # ── 3. Analyst feedback ────────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS nti_analyst_feedback (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    TEXT    NOT NULL,
            analyst_id      TEXT    DEFAULT 'analyst',
            original_nti    REAL,
            override_tier   TEXT    NOT NULL,       -- analyst's assessment
            reason          TEXT    DEFAULT '',
            created_at      TEXT    NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_feedback_narrative "
        "ON nti_analyst_feedback (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_nti_feedback_created "
        "ON nti_analyst_feedback (created_at)"
    )

    # ── 4. Seed the default weight set ────────────────────────────────────────
    import json
    default_weights = json.dumps({
        "cib":                  0.30,
        "velocity":             0.25,
        "source_unreliability": 0.20,
        "actor_risk":           0.15,
        "platform_spread":      0.10,
    })
    try:
        cursor.execute(
            """
            INSERT OR IGNORE INTO nti_weight_sets (name, weights, notes, active, created_at)
            VALUES (?, ?, ?, 1, datetime('now'))
            """,
            (
                "default_v1",
                default_weights,
                "Initial weight set. CIB highest-weighted (coordination is primary threat signal).",
            ),
        )
    except Exception:
        pass  # Postgres uses ON CONFLICT
