def apply(cursor):
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS generated_narratives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    posts_json TEXT NOT NULL,
    actors_json TEXT NOT NULL,
    risk_level TEXT,
    velocity TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
    )
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS generated_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    narrative_id INTEGER NOT NULL,
    response_text TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
    )
    cursor.execute(
        """
CREATE TABLE IF NOT EXISTS response_deployments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    narrative_id INTEGER NOT NULL,
    response_id INTEGER NOT NULL,
    channel TEXT NOT NULL,
    deployment_status TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
    )
