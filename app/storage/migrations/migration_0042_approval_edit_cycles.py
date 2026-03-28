"""Migration 0042 - add edit cycle tracking to content formats."""


def apply(cursor) -> None:
    _add_col(cursor, "content_formats", "edit_cycle_count", "INTEGER NOT NULL DEFAULT 0")


def _add_col(cursor, table: str, column: str, definition: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except Exception:
        pass
