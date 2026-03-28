"""Migration 0034 - Tenant isolation for measure/lifecycle side tables."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    table_names = (
        "lifecycle_transitions",
        "analyst_briefs",
        "ab_test_assignments",
        "ab_test_results",
        "narrative_mutations",
        "trajectory_followups",
        "prompt_framing_hints",
    )
    for table_name in table_names:
        _ensure_tenant_column(cursor, table_name)
        _backfill_default(cursor, table_name)

    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_lifecycle_transitions_tenant ON lifecycle_transitions (tenant_id)",
    )
    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_analyst_briefs_tenant ON analyst_briefs (tenant_id)",
    )
    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_ab_test_assignments_tenant ON ab_test_assignments (tenant_id)",
    )
    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_ab_test_results_tenant ON ab_test_results (tenant_id)",
    )
    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_narrative_mutations_tenant ON narrative_mutations (tenant_id)",
    )
    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_trajectory_followups_tenant ON trajectory_followups (tenant_id)",
    )
    _create_index(
        cursor,
        "CREATE INDEX IF NOT EXISTS idx_prompt_framing_hints_tenant ON prompt_framing_hints (tenant_id)",
    )


def _ensure_tenant_column(cursor, table_name: str) -> None:
    try:
        rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
        if not rows:
            return
        exists = any(row[1] == "tenant_id" for row in rows)
        if not exists:
            cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
            )
        return
    except Exception:
        pass

    try:
        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
        )
    except Exception:
        pass


def _backfill_default(cursor, table_name: str) -> None:
    try:
        cursor.execute(
            f"UPDATE {table_name} SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
            (DEFAULT_TENANT_ID,),
        )
    except Exception:
        try:
            cursor.execute(
                f"UPDATE {table_name} SET tenant_id = '{DEFAULT_TENANT_ID}' WHERE tenant_id IS NULL OR tenant_id = ''"
            )
        except Exception:
            pass


def _create_index(cursor, statement: str) -> None:
    try:
        cursor.execute(statement)
    except Exception:
        pass
