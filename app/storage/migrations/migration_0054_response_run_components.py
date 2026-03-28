from __future__ import annotations


def apply(cursor):
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS response_run_components (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            stage_name TEXT NOT NULL,
            component_type TEXT NOT NULL,
            component_key TEXT NOT NULL,
            content TEXT NOT NULL,
            score_json TEXT,
            failure_reasons_json TEXT,
            source_stage_id INTEGER,
            version INTEGER NOT NULL DEFAULT 1,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
        )
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_response_run_components_tenant_run
        ON response_run_components(tenant_id, run_id, component_type, created_at)
        """
    )
