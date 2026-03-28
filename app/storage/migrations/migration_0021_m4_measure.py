"""Migration 0021 — M4 Measure: Trajectory, A/B Testing, ROI.

New tables:

1. narrative_trajectory
   Time-series snapshots of NTI score + velocity for each narrative.
   Captured at: T=0 (deployment), T+24h, T+72h.
   Enables before/after curves and attribution modeling.

2. ab_test_assignments
   Records which content variant (A or B) was assigned to which channel
   for each deployment, enabling winner detection.

3. ab_test_results
   Engagement signals collected after deployment (impressions, clicks,
   shares — from API callbacks or manual analyst input).

4. roi_snapshots
   Aggregated ROI metrics per pipeline run: MTTD, MTTR, reach, effectiveness.
   Powers the client ROI dashboard and weekly report.
"""


def apply(cursor) -> None:
    # ── 1. Narrative trajectory ───────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS narrative_trajectory (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    INTEGER NOT NULL,
            snapshot_type   TEXT    NOT NULL,  -- 'pre_deploy' / 't24h' / 't72h' / 'current'
            nti_score       REAL,
            nti_tier        TEXT,
            velocity        REAL,
            post_count      INTEGER,
            lifecycle_state TEXT,
            recorded_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trajectory_narrative "
        "ON narrative_trajectory (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trajectory_type "
        "ON narrative_trajectory (snapshot_type)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trajectory_recorded "
        "ON narrative_trajectory (recorded_at)"
    )

    # ── 2. A/B test assignments ───────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ab_test_assignments (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            test_id         TEXT    NOT NULL,   -- UUID grouping paired deployments
            narrative_id    INTEGER NOT NULL,
            variant         TEXT    NOT NULL,   -- 'A' or 'B'
            format_id       INTEGER NOT NULL,   -- content_formats.id
            format_type     TEXT    NOT NULL,
            channel         TEXT    NOT NULL,
            created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_ab_test_id "
        "ON ab_test_assignments (test_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_ab_narrative "
        "ON ab_test_assignments (narrative_id)"
    )

    # ── 3. A/B test results ───────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ab_test_results (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            test_id         TEXT    NOT NULL,
            variant         TEXT    NOT NULL,   -- 'A' or 'B'
            impressions     INTEGER DEFAULT 0,
            engagements     INTEGER DEFAULT 0,  -- clicks + shares + replies
            shares          INTEGER DEFAULT 0,
            velocity_delta  REAL,              -- post-deployment velocity change
            winner          INTEGER DEFAULT 0,  -- 1 if this variant won
            recorded_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_ab_results_test_variant "
        "ON ab_test_results (test_id, variant)"
    )

    # ── 4. ROI snapshots ──────────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS roi_snapshots (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            pipeline_run_id     TEXT,           -- correlation ID from pipeline run
            narratives_detected INTEGER DEFAULT 0,
            narratives_deployed INTEGER DEFAULT 0,
            mttd_minutes        REAL,           -- mean time to detection
            mttr_minutes        REAL,           -- mean time to response
            effectiveness_rate  REAL,           -- fraction of deployments rated effective
            total_reach         INTEGER DEFAULT 0,
            critical_count      INTEGER DEFAULT 0,
            high_count          INTEGER DEFAULT 0,
            computed_at         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_roi_computed "
        "ON roi_snapshots (computed_at DESC)"
    )
