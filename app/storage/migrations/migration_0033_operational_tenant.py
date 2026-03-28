"""Migration 0033 - Tenant isolation for customer-derived operational tables."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    _ensure_tenant_column(cursor, "collector_runs")
    _ensure_tenant_column(cursor, "dead_letter_events")
    _ensure_tenant_column(cursor, "audit_log")
    _ensure_tenant_column(cursor, "event_queue")

    for table_name in ("collector_runs", "dead_letter_events", "audit_log", "event_queue"):
        _backfill_default(cursor, table_name)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_collector_runs_tenant ON collector_runs (tenant_id)")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_dead_letter_events_tenant ON dead_letter_events (tenant_id)"
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_log_tenant ON audit_log (tenant_id)")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_event_queue_tenant_queue_id ON event_queue (tenant_id, queue_name, id)"
    )


def _ensure_tenant_column(cursor, table_name: str) -> None:
    try:
        rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
        exists = any(row[1] == "tenant_id" for row in rows)
        if not exists:
            cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
            )
        return
    except Exception:
        pass

    cursor.execute(
        f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
    )


def _backfill_default(cursor, table_name: str) -> None:
    try:
        cursor.execute(
            f"UPDATE {table_name} SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
            (DEFAULT_TENANT_ID,),
        )
    except Exception:
        cursor.execute(
            f"UPDATE {table_name} SET tenant_id = '{DEFAULT_TENANT_ID}' WHERE tenant_id IS NULL OR tenant_id = ''"
        )
