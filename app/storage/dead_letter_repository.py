import json
from datetime import datetime, timezone

import pandas as pd

from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar


def record_dead_letter(queue_name: str, payload: dict | None, error_message: str, stage: str):
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO dead_letter_events
        (queue_name, stage, payload, error_message, created_at, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            queue_name,
            stage,
            json.dumps(payload or {}),
            str(error_message)[:2000],
            datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()


def get_recent_dead_letters(limit: int = 20, offset: int = 0) -> tuple[pd.DataFrame, int]:
    conn = get_connection()
    tenant_filter, tenant_params = tenant_clause()
    frame = read_sql_query(
        f"""
        SELECT queue_name, stage, payload, error_message, created_at
        FROM dead_letter_events
        WHERE {tenant_filter}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        conn,
        params=tuple(tenant_params + [limit, offset]),
    )
    total_row = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM dead_letter_events WHERE {tenant_filter}",
        tuple(tenant_params),
    )
    return frame, scalar(total_row.fetchone(), "total") or 0


def get_dead_letter_count() -> int:
    conn = get_connection()
    tenant_filter, tenant_params = tenant_clause()
    row = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM dead_letter_events WHERE {tenant_filter}",
        tuple(tenant_params),
    ).fetchone()
    return scalar(row, "total") or 0
