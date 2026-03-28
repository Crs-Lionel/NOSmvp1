"""Migration 0040 - add deployment idempotency key."""


def apply(cursor) -> None:
    _add_col(cursor, "response_deployments", "idempotency_key", "TEXT")
    cursor.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_response_deployments_idempotency
        ON response_deployments (tenant_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL
        """
    )


def _add_col(cursor, table: str, column: str, definition: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except Exception:
        pass
