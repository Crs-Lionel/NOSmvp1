def apply(cursor):
    cursor.execute("DROP VIEW IF EXISTS activity_stream")
    cursor.execute("""
CREATE VIEW activity_stream AS
SELECT
    CAST(n.id AS TEXT) AS record_id,
    'narratives' AS storage_table,
    NULL AS platform,
    n.source,
    NULL AS community,
    n.author,
    NULL AS title,
    n.content,
    n.url,
    n.created_at,
    NULL AS language,
    n.analysis
FROM narratives n
UNION ALL
SELECT
    event_id AS record_id,
    'narrative_events' AS storage_table,
    platform,
    source,
    community,
    author,
    title,
    content,
    url,
    created_at,
    language,
    analysis
FROM narrative_events
""")
