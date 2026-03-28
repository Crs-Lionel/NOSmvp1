"""Migration 0037 - Promote prompt framing hints to managed schema."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS prompt_framing_hints (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            narrative_id INTEGER NOT NULL,
            format_type  TEXT NOT NULL,
            framing_hint TEXT NOT NULL,
            test_id      TEXT,
            winner_score REAL,
            created_at   TEXT NOT NULL,
            tenant_id    TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_prompt_framing_hints_narrative "
        "ON prompt_framing_hints (narrative_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_prompt_framing_hints_tenant "
        "ON prompt_framing_hints (tenant_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_prompt_framing_hints_tenant_narrative "
        "ON prompt_framing_hints (tenant_id, narrative_id)"
    )
