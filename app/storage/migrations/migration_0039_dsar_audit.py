"""Migration 0039 — DSAR audit table.

Records every data subject deletion request (dry-run or executed) for
compliance and audit purposes. Immutable: no UPDATE or DELETE should
ever touch this table.
"""


def apply(cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS dsar_audit (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_ref   TEXT    NOT NULL,
            tenant_id    TEXT    NOT NULL,
            analyst_id   TEXT    NOT NULL,
            rows_deleted TEXT    NOT NULL DEFAULT '{}',  -- JSON object: table -> count
            errors       TEXT    NOT NULL DEFAULT '[]',  -- JSON array of error strings
            requested_at TEXT    NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_dsar_audit_entity "
        "ON dsar_audit (entity_ref)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_dsar_audit_tenant "
        "ON dsar_audit (tenant_id, requested_at)"
    )
