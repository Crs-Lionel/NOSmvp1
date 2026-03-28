def apply(cursor):
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS event_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_name TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_event_queue_name_id ON event_queue(queue_name, id)"
    )
