"""Migration 0020 — M3 Deployment Layer.

Upgrades:

1. generated_responses: add approval workflow columns
   - format_type       TEXT  — social_post / thread / article / whatsapp / image_prompt / audio_script / video_script
   - approval_status   TEXT  — PENDING / APPROVED / REJECTED / EDIT_REQUESTED
   - approved_by       TEXT  — analyst ID
   - approved_at       TEXT  — ISO timestamp
   - edit_note         TEXT  — analyst note when EDIT_REQUESTED
   - edited_text       TEXT  — analyst-modified version of response_text

2. response_deployments: add delivery tracking columns
   - post_url          TEXT  — URL of published content
   - reach_estimate    INTEGER
   - error_message     TEXT  — last error if FAILED
   - retry_count       INTEGER DEFAULT 0
   - deployed_at       TEXT  — ISO timestamp of successful delivery

3. content_formats (new table)
   Stores all generated format variants per response record.
   Allows one narrative → one response → many format variants.
"""


def apply(cursor) -> None:
    # ── 0. Ensure base tables exist (idempotent) ──────────────────────────────
    # These are created by migration 0009, but we guard here for standalone runs
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS generated_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id INTEGER NOT NULL,
            response_text TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS response_deployments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id INTEGER NOT NULL,
            response_id INTEGER NOT NULL,
            channel TEXT NOT NULL,
            deployment_status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS dead_letter_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            queue_name TEXT NOT NULL,
            stage TEXT NOT NULL,
            payload TEXT NOT NULL,
            error_message TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # ── 1. Upgrade generated_responses ───────────────────────────────────────
    _add_col(cursor, "generated_responses", "format_type", "TEXT NOT NULL DEFAULT 'default'")
    _add_col(cursor, "generated_responses", "approval_status", "TEXT NOT NULL DEFAULT 'PENDING'")
    _add_col(cursor, "generated_responses", "approved_by", "TEXT")
    _add_col(cursor, "generated_responses", "approved_at", "TEXT")
    _add_col(cursor, "generated_responses", "edit_note", "TEXT")
    _add_col(cursor, "generated_responses", "edited_text", "TEXT")

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_responses_approval "
        "ON generated_responses (approval_status)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_responses_format "
        "ON generated_responses (format_type)"
    )

    # ── 2. Upgrade response_deployments ──────────────────────────────────────
    _add_col(cursor, "response_deployments", "post_url", "TEXT")
    _add_col(cursor, "response_deployments", "reach_estimate", "INTEGER")
    _add_col(cursor, "response_deployments", "error_message", "TEXT")
    _add_col(cursor, "response_deployments", "retry_count", "INTEGER NOT NULL DEFAULT 0")
    _add_col(cursor, "response_deployments", "deployed_at", "TEXT")

    # ── 3. Content formats table ─────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS content_formats (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    INTEGER NOT NULL,
            response_id     INTEGER NOT NULL,
            format_type     TEXT    NOT NULL,    -- social_post/thread/article/whatsapp/image_prompt/audio_script/video_script
            content         TEXT    NOT NULL,
            word_count      INTEGER,
            char_count      INTEGER,
            quality_score   REAL,               -- 0-1 from LLM evaluator
            approval_status TEXT    NOT NULL DEFAULT 'PENDING',
            created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_content_formats_narrative "
        "ON content_formats (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_content_formats_format "
        "ON content_formats (format_type)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_content_formats_approval "
        "ON content_formats (approval_status)"
    )

    # ── 4. Approval audit log ─────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS approval_audit (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            response_id     INTEGER NOT NULL,
            content_format_id INTEGER,          -- if action was on a specific format
            action          TEXT    NOT NULL,   -- APPROVED/REJECTED/EDIT_REQUESTED/EDITED
            analyst_id      TEXT    NOT NULL DEFAULT 'analyst',
            note            TEXT    DEFAULT '',
            created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_approval_audit_response "
        "ON approval_audit (response_id)"
    )


def _add_col(cursor, table: str, column: str, definition: str) -> None:
    """Add column if it doesn't already exist (SQLite-safe)."""
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except Exception:
        pass  # column already exists
