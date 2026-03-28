def apply(cursor):
    cursor.execute("""
CREATE TABLE IF NOT EXISTS collector_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collector_name TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT,
    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP NOT NULL
)
""")

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_collector_runs_finished_at ON collector_runs(finished_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_collector_runs_status ON collector_runs(status)"
    )
