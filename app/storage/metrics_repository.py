import pandas as pd

from app.storage.database import get_connection
from app.services.tenant_context import tenant_clause
from app.services.queue_provider import get_queue_provider
from app.storage.audit_repository import get_audit_summary
from app.storage.dead_letter_repository import get_dead_letter_count
from app.storage.run_history_repository import get_run_summary
from app.storage.sql_backend import execute, read_sql_query, scalar
from app.storage.worker_state_repository import get_worker_state_summary


def get_system_metrics() -> dict:
    conn = get_connection()
    t_clause, t_params = tenant_clause()

    metrics = {
        "activity_rows": 0,
        "event_rows": 0,
        "legacy_rows": 0,
        "classified_rows": 0,
        "unclassified_rows": 0,
        "sources": 0,
        "dead_letter_rows": 0,
    }

    activity_row = execute(conn, f"SELECT COUNT(*) FROM activity_stream WHERE {t_clause}", t_params).fetchone()
    event_row = execute(conn, f"SELECT COUNT(*) FROM narrative_events WHERE {t_clause}", t_params).fetchone()
    legacy_row = execute(conn, "SELECT COUNT(*) FROM narratives").fetchone()
    classified_row = execute(
        conn,
        f"SELECT COUNT(*) FROM activity_stream WHERE analysis IS NOT NULL AND {t_clause}",
        t_params,
    ).fetchone()
    unclassified_row = execute(
        conn,
        f"SELECT COUNT(*) FROM activity_stream WHERE analysis IS NULL AND {t_clause}",
        t_params,
    ).fetchone()
    source_row = execute(
        conn,
        f"SELECT COUNT(DISTINCT source) FROM activity_stream WHERE source IS NOT NULL AND {t_clause}",
        t_params,
    ).fetchone()

    metrics["activity_rows"] = scalar(activity_row)
    metrics["event_rows"] = scalar(event_row)
    metrics["legacy_rows"] = scalar(legacy_row)
    metrics["classified_rows"] = scalar(classified_row)
    metrics["unclassified_rows"] = scalar(unclassified_row)
    metrics["sources"] = scalar(source_row)
    metrics["collector_runs_24h"] = get_run_summary(hours=24)["total_runs"]
    metrics["collector_failures_24h"] = get_run_summary(hours=24)["failed_runs"]
    metrics["dead_letter_rows"] = get_dead_letter_count()
    metrics["queue_depth"] = get_queue_provider().depth()
    metrics["audit_events_24h"] = get_audit_summary(hours=24)["total_events"]
    metrics["audit_denied_24h"] = get_audit_summary(hours=24)["denied_events"]
    metrics["worker_state"] = get_worker_state_summary()
    metrics["worker_leases"] = get_queue_provider().lease_state()

    return metrics


def get_source_breakdown(limit: int = 10) -> pd.DataFrame:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    query = """
    SELECT source, COUNT(*) AS posts
    FROM activity_stream
    WHERE source IS NOT NULL AND {tenant_clause}
    GROUP BY source
    ORDER BY posts DESC
    LIMIT ?
    """
    return read_sql_query(query.format(tenant_clause=t_clause), conn, params=(*t_params, limit))
