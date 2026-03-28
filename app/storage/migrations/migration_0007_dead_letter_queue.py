def apply(cursor):
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS dead_letter_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_name TEXT NOT NULL,
    stage TEXT NOT NULL,
    payload TEXT NOT NULL,
    error_message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_dead_letter_created_at ON dead_letter_events(created_at)"
    )
