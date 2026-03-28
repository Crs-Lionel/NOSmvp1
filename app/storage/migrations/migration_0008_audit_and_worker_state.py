def apply(cursor):
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    resource TEXT NOT NULL,
    detail TEXT,
    correlation_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
    )
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS worker_state (
    worker_name TEXT PRIMARY KEY,
    worker_kind TEXT NOT NULL,
    queue_backend TEXT NOT NULL,
    status TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    metadata TEXT NOT NULL
)
"""
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON audit_log(created_at)"
    )
