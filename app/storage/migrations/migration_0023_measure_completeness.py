"""Migration 0023 — MEASURE Pillar Completeness.

Formalises tables that were previously created ad-hoc by intelligence modules
and adds media-asset columns required now that image/audio generation is live.

New tables (previously ad-hoc):
  - narrative_mutations       framing-shift detection records
  - trajectory_followups      scheduled T+24h / T+72h NTI snapshots

New columns on existing tables:
  content_formats:
    + image_url               URL or data-URL of generated image
    + image_model             e.g. 'dall-e-3' or 'stable-diffusion-xl'
    + image_cost_usd          cost of image generation API call
    + audio_url               file path or data-URL of generated audio
    + audio_model             e.g. 'eleven_multilingual_v2' or 'tts-1-hd'
    + audio_cost_usd          cost of TTS API call
    + audio_duration_seconds  estimated playback duration

  tenant_api_keys (migration 0022):
    + last_used_at            already declared there; this migration is a no-op
                              for that column but adds an index

All additions are non-breaking: additive only, existing data preserved.
"""


def apply(cursor) -> None:
    # ── 1. narrative_mutations (formalise ad-hoc table) ───────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS narrative_mutations (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id        INTEGER NOT NULL,
            detected_at         TEXT    NOT NULL,
            bucket_start        TEXT,
            bucket_end          TEXT,
            similarity_score    REAL,
            original_framing    TEXT,
            new_framing         TEXT,
            event_count_before  INTEGER DEFAULT 0,
            event_count_after   INTEGER DEFAULT 0,
            analyst_verified    INTEGER DEFAULT 0,
            created_at          TEXT    NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_mutations_narrative "
        "ON narrative_mutations (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_mutations_detected "
        "ON narrative_mutations (detected_at DESC)"
    )

    # ── 2. trajectory_followups (scheduled NTI evaluation tasks) ─────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS trajectory_followups (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id    INTEGER NOT NULL,
            response_id     INTEGER NOT NULL,
            pre_snap_id     INTEGER,
            due_at          TEXT    NOT NULL,
            snapshot_type   TEXT    NOT NULL,   -- 't24h' | 't72h'
            completed       INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_followups_due "
        "ON trajectory_followups (due_at) WHERE completed = 0"
    )

    # ── 3. content_formats — media asset columns ──────────────────────────────
    _media_columns = [
        ("image_url",              "TEXT"),
        ("image_model",            "TEXT"),
        ("image_cost_usd",         "REAL"),
        ("audio_url",              "TEXT"),
        ("audio_model",            "TEXT"),
        ("audio_cost_usd",         "REAL"),
        ("audio_duration_seconds", "REAL"),
    ]

    for col_name, col_type in _media_columns:
        try:
            cursor.execute(
                f"ALTER TABLE content_formats ADD COLUMN {col_name} {col_type}"
            )
        except Exception:
            pass  # Column already exists — SQLite doesn't support IF NOT EXISTS

    # ── 4. Index on tenant_api_keys.last_used_at (query optimisation) ────────
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_api_keys_last_used "
            "ON tenant_api_keys (last_used_at)"
        )
    except Exception:
        pass
