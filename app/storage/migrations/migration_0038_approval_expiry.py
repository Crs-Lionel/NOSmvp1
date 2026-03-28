"""Migration 0038 — Approval queue expiry.

Adds expires_at to content_formats so stale pending items can be auto-expired
rather than deployed against a narrative that may have already mutated or died.

- content_formats.expires_at TEXT  — ISO UTC timestamp; NULL means no expiry
- content_formats.expired_at TEXT  — set when the system auto-expires an item
"""


def apply(cursor) -> None:
    _add_col(cursor, "content_formats", "expires_at", "TEXT")
    _add_col(cursor, "content_formats", "expired_at", "TEXT")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_content_formats_expires "
        "ON content_formats (expires_at) WHERE expires_at IS NOT NULL"
    )


def _add_col(cursor, table: str, column: str, definition: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except Exception:
        pass  # column already exists
