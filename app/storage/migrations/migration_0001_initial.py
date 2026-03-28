def apply(cursor):
    cursor.execute("""
CREATE TABLE IF NOT EXISTS narratives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT,
    content TEXT,
    author TEXT,
    url TEXT,
    sentiment TEXT,
    narrative_type TEXT,
    risk_score TEXT,
    target_entity TEXT,
    analysis TEXT,
    response TEXT,
    deployed INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")

    cursor.execute("""
CREATE TABLE IF NOT EXISTS narrative_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT,
    narrative_label TEXT,
    first_seen TIMESTAMP,
    last_seen TIMESTAMP,
    total_posts INTEGER,
    risk_level TEXT,
    velocity TEXT
)
""")

    cursor.execute("""
CREATE TABLE IF NOT EXISTS narrative_events (
    event_id TEXT PRIMARY KEY,
    platform TEXT,
    source TEXT,
    community TEXT,
    author TEXT,
    title TEXT,
    content TEXT,
    url TEXT,
    created_at TIMESTAMP,
    language TEXT,
    metadata TEXT
)
""")

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_narratives_created_at ON narratives(created_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_narratives_source ON narratives(source)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_events_created_at ON narrative_events(created_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_events_platform ON narrative_events(platform)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_memory_label ON narrative_memory(narrative_label)"
    )
