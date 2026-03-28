from datetime import datetime, timezone

import pandas as pd

from app.services.tenant_context import get_tenant_id, tenant_clause
from app.services.tracing import get_trace_context
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar


def record_audit_event(
    *,
    actor_type: str,
    actor_id: str,
    role: str,
    action: str,
    status: str,
    resource: str,
    detail: str | None = None,
):
    conn = get_connection()
    trace_context = get_trace_context()
    execute(
        conn,
        """
        INSERT INTO audit_log
        (actor_type, actor_id, role, action, status, resource, detail, correlation_id, created_at, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_type,
            actor_id,
            role,
            action,
            status,
            resource,
            (detail or "")[:2000] or None,
            trace_context["correlation_id"],
            datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()


def get_recent_audit_events(limit: int = 50, offset: int = 0) -> tuple[pd.DataFrame, int]:
    conn = get_connection()
    tenant_filter, tenant_params = tenant_clause()
    frame = read_sql_query(
        f"""
        SELECT actor_type, actor_id, role, action, status, resource, detail, correlation_id, created_at
        FROM audit_log
        WHERE {tenant_filter}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        conn,
        params=tuple(tenant_params + [limit, offset]),
    )
    total_row = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM audit_log WHERE {tenant_filter}",
        tuple(tenant_params),
    ).fetchone()
    return frame, scalar(total_row, "total") or 0


def get_audit_summary(hours: int = 24) -> dict:
    conn = get_connection()
    since = datetime.now(timezone.utc).timestamp() - (hours * 3600)
    since_dt = datetime.fromtimestamp(since, tz=timezone.utc).isoformat()
    tenant_filter, tenant_params = tenant_clause()
    total_row = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM audit_log WHERE created_at >= ? AND {tenant_filter}",
        tuple([since_dt] + tenant_params),
    ).fetchone()
    denied_row = execute(
        conn,
        f"""
        SELECT COUNT(*) AS total FROM audit_log
        WHERE created_at >= ? AND status = 'denied' AND {tenant_filter}
        """,
        tuple([since_dt] + tenant_params),
    ).fetchone()
    return {
        "window_hours": hours,
        "total_events": scalar(total_row, "total") or 0,
        "denied_events": scalar(denied_row, "total") or 0,
    }
