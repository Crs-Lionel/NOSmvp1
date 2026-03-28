"""Migration 0030 — Add tenant_id to activity_stream view.

Rebuilds the consolidated activity view so application-level tenant filters can
scope reads consistently after the multi-tenant schema changes in migration 0022.
"""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def _has_column(cursor, table_name: str, column_name: str) -> bool:
    try:
        rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
        return any(row[1] == column_name for row in rows)
    except Exception:
        rows = cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = %s
            """,
            (table_name,),
        ).fetchall()
        return any(
            (row[0] if not isinstance(row, dict) else row.get("column_name")) == column_name
            for row in rows
        )


def apply(cursor):
    cursor.execute("DROP VIEW IF EXISTS activity_stream")

    event_tenant = (
        "tenant_id"
        if _has_column(cursor, "narrative_events", "tenant_id")
        else f"'{DEFAULT_TENANT_ID}'"
    )

    cursor.execute(
        f"""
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
    n.analysis,
    '{DEFAULT_TENANT_ID}' AS tenant_id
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
    analysis,
    {event_tenant} AS tenant_id
FROM narrative_events
"""
    )
