"""Migration 0010 — data retention support.

Adds an `expires_at` column to `narrative_events` and `dead_letter_queue`
so the purge worker can delete rows older than the configured retention window
without a full-table scan on `created_at`.
"""


def _column_exists(cursor, table_name: str, column_name: str) -> bool:
    rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(row[1] == column_name for row in rows)


def _table_exists(cursor, table_name: str) -> bool:
    row = cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def apply(cursor) -> None:
    if _table_exists(cursor, "narrative_events") and not _column_exists(cursor, "narrative_events", "expires_at"):
        cursor.execute(
            """
            ALTER TABLE narrative_events
            ADD COLUMN expires_at TEXT DEFAULT NULL
            """
        )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_narrative_events_expires_at
        ON narrative_events (expires_at)
        WHERE expires_at IS NOT NULL
        """
    )
    dead_letter_table = None
    if _table_exists(cursor, "dead_letter_queue"):
        dead_letter_table = "dead_letter_queue"
    elif _table_exists(cursor, "dead_letter_events"):
        dead_letter_table = "dead_letter_events"

    if dead_letter_table and not _column_exists(cursor, dead_letter_table, "expires_at"):
        cursor.execute(
            """
            ALTER TABLE {table_name}
            ADD COLUMN expires_at TEXT DEFAULT NULL
            """
            .format(table_name=dead_letter_table)
        )
    if dead_letter_table:
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_dead_letter_expires_at
            ON {table_name} (expires_at)
            WHERE expires_at IS NOT NULL
            """.format(table_name=dead_letter_table)
        )
