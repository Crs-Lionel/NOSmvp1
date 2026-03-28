"""Migration 0052 - investigation workspace persistence."""


def _table_exists(cursor, table_name: str) -> bool:
    row = cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def apply(cursor) -> None:
    if not _table_exists(cursor, "narrative_annotations"):
        cursor.execute(
            """
            CREATE TABLE narrative_annotations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                narrative_id INTEGER NOT NULL,
                analyst_id TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT,
                tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_narrative_annotations_tenant_narrative "
            "ON narrative_annotations (tenant_id, narrative_id, created_at DESC)"
        )

    if not _table_exists(cursor, "investigation_snapshots"):
        cursor.execute(
            """
            CREATE TABLE investigation_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                narrative_id INTEGER NOT NULL,
                analyst_id TEXT NOT NULL,
                title TEXT NOT NULL,
                summary_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_investigation_snapshots_tenant_narrative "
            "ON investigation_snapshots (tenant_id, narrative_id, created_at DESC)"
        )
