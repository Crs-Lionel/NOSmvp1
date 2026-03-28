import hashlib
import json
import uuid


def _column_exists(cursor, table_name, column_name):
    rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(row[1] == column_name for row in rows)


def _compute_legacy_fingerprint(source, content, url, created_at):
    payload = "||".join(
        [
            "legacy_narrative",
            (source or "").strip(),
            "",
            (content or "").strip(),
            (url or "").strip(),
            str(created_at or ""),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _recreate_activity_stream_view(cursor):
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
LEFT JOIN narrative_events e
    ON e.legacy_narrative_id = n.id
WHERE e.legacy_narrative_id IS NULL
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


def apply(cursor):
    if not _column_exists(cursor, "narrative_events", "legacy_narrative_id"):
        cursor.execute(
            "ALTER TABLE narrative_events ADD COLUMN legacy_narrative_id INTEGER"
        )

    rows = cursor.execute(
        """
        SELECT id, source, content, author, url, analysis, created_at
        FROM narratives
        """
    ).fetchall()

    for row in rows:
        legacy_id = row[0]
        source = row[1]
        content = row[2]
        author = row[3]
        url = row[4]
        analysis = row[5]
        created_at = row[6]

        fingerprint = _compute_legacy_fingerprint(source, content, url, created_at)
        event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, fingerprint))
        metadata = json.dumps(
            {
                "migrated_from": "narratives",
                "legacy_narrative_id": legacy_id,
            }
        )

        cursor.execute(
            """
            INSERT OR IGNORE INTO narrative_events
            (
                event_id,
                fingerprint,
                legacy_narrative_id,
                platform,
                source,
                community,
                author,
                title,
                content,
                url,
                created_at,
                language,
                analysis,
                metadata
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                fingerprint,
                legacy_id,
                "legacy",
                source,
                "legacy_import",
                author,
                None,
                content,
                url,
                created_at,
                "en",
                analysis,
                metadata,
            ),
        )

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_events_legacy_narrative_id ON narrative_events(legacy_narrative_id)"
    )
    _recreate_activity_stream_view(cursor)
