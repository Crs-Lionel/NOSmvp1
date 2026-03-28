"""Migration 0053 - response run orchestration state."""


def _table_exists(cursor, table_name: str) -> bool:
    row = cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def apply(cursor) -> None:
    if not _table_exists(cursor, "response_runs"):
        cursor.execute(
            """
            CREATE TABLE response_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                narrative_id INTEGER NOT NULL,
                strategy_id TEXT NOT NULL DEFAULT 'rebuttal',
                mission_type TEXT,
                initiated_by TEXT NOT NULL,
                run_status TEXT NOT NULL DEFAULT 'PENDING',
                current_stage TEXT NOT NULL DEFAULT 'research_pack',
                research_pack_json TEXT,
                context_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                completed_at TEXT,
                tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_response_runs_tenant_narrative "
            "ON response_runs (tenant_id, narrative_id, created_at DESC)"
        )

    if not _table_exists(cursor, "response_run_stages"):
        cursor.execute(
            """
            CREATE TABLE response_run_stages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                stage_name TEXT NOT NULL,
                stage_order INTEGER NOT NULL DEFAULT 0,
                attempt_number INTEGER NOT NULL DEFAULT 1,
                stage_status TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                input_json TEXT,
                output_json TEXT,
                evaluation_json TEXT,
                diagnosis_json TEXT,
                started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                completed_at TEXT,
                tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_response_run_stages_tenant_run "
            "ON response_run_stages (tenant_id, run_id, stage_order, started_at)"
        )
