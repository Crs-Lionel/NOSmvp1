from datetime import datetime, timezone

import pandas as pd

from app.services.tenant_context import get_tenant_id, tenant_clause
from app.schemas import CollectorRunRecord
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar


def record_collector_run(collector_name: str, status: str, started_at, finished_at, error_message=None):
    record = CollectorRunRecord.model_validate(
        {
            "collector_name": collector_name,
            "status": status,
            "started_at": started_at,
            "finished_at": finished_at,
            "error_message": error_message,
        }
    )
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO collector_runs
        (collector_name, status, error_message, started_at, finished_at, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            record.collector_name,
            record.status,
            record.error_message,
            _normalize_timestamp(record.started_at),
            _normalize_timestamp(record.finished_at),
            get_tenant_id(),
        ),
    )
    conn.commit()


def get_recent_collector_runs(
    limit: int = 20,
    offset: int = 0,
    status_filter: str | None = None,
) -> tuple[pd.DataFrame, int]:
    conn = get_connection()
    tenant_filter, tenant_params = tenant_clause()
    where_parts = [tenant_filter]
    params = []
    if status_filter:
        where_parts.append("status = ?")
        params.append(status_filter)
    where_clause = f"WHERE {' AND '.join(where_parts)}"
    query = f"""
    SELECT collector_name, status, error_message, started_at, finished_at
    FROM collector_runs
    {where_clause}
    ORDER BY finished_at DESC
    LIMIT ? OFFSET ?
    """
    count_row = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM collector_runs {where_clause}",
        tuple(tenant_params + params),
    ).fetchone()
    frame = read_sql_query(
        query,
        conn,
        params=tuple(tenant_params + params + [limit, offset]),
    )
    return frame, scalar(count_row, "total") or 0


def get_recent_failures(limit: int = 10) -> pd.DataFrame:
    conn = get_connection()
    tenant_filter, tenant_params = tenant_clause()
    query = """
    SELECT collector_name, error_message, finished_at
    FROM collector_runs
    WHERE status = 'failed' AND {tenant_filter}
    ORDER BY finished_at DESC
    LIMIT ?
    """.format(tenant_filter=tenant_filter)
    return read_sql_query(query, conn, params=tuple(tenant_params + [limit]))


def get_run_summary(hours: int = 24) -> dict:
    conn = get_connection()
    since = datetime.now(timezone.utc).timestamp() - (hours * 3600)
    since_dt = datetime.fromtimestamp(since, tz=timezone.utc).isoformat()
    tenant_filter, tenant_params = tenant_clause()

    total = execute(
        conn,
        f"SELECT COUNT(*) FROM collector_runs WHERE finished_at >= ? AND {tenant_filter}",
        tuple([since_dt] + tenant_params),
    ).fetchone()
    failures = execute(
        conn,
        f"""
        SELECT COUNT(*) FROM collector_runs
        WHERE finished_at >= ? AND status = 'failed' AND {tenant_filter}
        """,
        tuple([since_dt] + tenant_params),
    ).fetchone()

    return {
        "window_hours": hours,
        "total_runs": scalar(total),
        "failed_runs": scalar(failures),
        "successful_runs": scalar(total) - scalar(failures),
    }


def get_collector_health_summary(hours: int = 24) -> dict[str, dict]:
    conn = get_connection()
    since = datetime.now(timezone.utc).timestamp() - (hours * 3600)
    since_dt = datetime.fromtimestamp(since, tz=timezone.utc).isoformat()
    tenant_filter, tenant_params = tenant_clause()

    grouped_rows = execute(
        conn,
        f"""
        SELECT collector_name,
               COUNT(*) AS total_runs,
               SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_runs,
               SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successful_runs,
               MAX(finished_at) AS last_finished_at,
               MAX(CASE WHEN status = 'success' THEN finished_at END) AS last_success_at,
               MAX(CASE WHEN status = 'failed' THEN finished_at END) AS last_failure_at
        FROM collector_runs
        WHERE finished_at >= ? AND {tenant_filter}
        GROUP BY collector_name
        """,
        tuple([since_dt] + tenant_params),
    ).fetchall()

    summary: dict[str, dict] = {}
    for row in grouped_rows:
        record = dict(row)
        total_runs = int(record.get("total_runs") or 0)
        failed_runs = int(record.get("failed_runs") or 0)
        successful_runs = int(record.get("successful_runs") or 0)
        success_rate = round(successful_runs / total_runs, 4) if total_runs else None
        summary[record["collector_name"]] = {
            "window_hours": hours,
            "total_runs": total_runs,
            "failed_runs": failed_runs,
            "successful_runs": successful_runs,
            "success_rate": success_rate,
            "last_finished_at": record.get("last_finished_at"),
            "last_success_at": record.get("last_success_at"),
            "last_failure_at": record.get("last_failure_at"),
        }

    return summary


def _normalize_timestamp(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value
