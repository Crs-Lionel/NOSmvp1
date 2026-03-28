import json
from datetime import datetime, timezone

import pandas as pd

from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar


def record_worker_heartbeat(
    worker_name: str,
    worker_kind: str,
    queue_backend: str,
    status: str,
    metadata: dict | None = None,
):
    conn = get_connection()
    if not _worker_state_table_exists(conn):
        return
    execute(
        conn,
        """
        INSERT INTO worker_state
        (worker_name, worker_kind, queue_backend, status, heartbeat_at, metadata)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(worker_name) DO UPDATE SET
            worker_kind = excluded.worker_kind,
            queue_backend = excluded.queue_backend,
            status = excluded.status,
            heartbeat_at = excluded.heartbeat_at,
            metadata = excluded.metadata
        """,
        (
            worker_name,
            worker_kind,
            queue_backend,
            status,
            datetime.now(timezone.utc).isoformat(),
            json.dumps(metadata or {}),
        ),
    )
    conn.commit()


def get_worker_state() -> pd.DataFrame:
    conn = get_connection()
    if not _worker_state_table_exists(conn):
        return pd.DataFrame(
            columns=["worker_name", "worker_kind", "queue_backend", "status", "heartbeat_at", "metadata"]
        )
    frame = read_sql_query(
        """
        SELECT worker_name, worker_kind, queue_backend, status, heartbeat_at, metadata
        FROM worker_state
        ORDER BY worker_name ASC
        """,
        conn,
    )
    if not frame.empty and "metadata" in frame.columns:
        frame["metadata"] = frame["metadata"].apply(
            lambda value: json.loads(value) if isinstance(value, str) and value else {}
        )
    return frame


def get_worker_state_by_name(worker_name: str) -> dict | None:
    conn = get_connection()
    if not _worker_state_table_exists(conn):
        return None
    row = execute(
        conn,
        """
        SELECT worker_name, worker_kind, queue_backend, status, heartbeat_at, metadata
        FROM worker_state
        WHERE worker_name = ?
        """,
        (worker_name,),
    ).fetchone()
    if row is None:
        return None
    record = dict(row)
    metadata = record.get("metadata")
    if isinstance(metadata, str) and metadata:
        record["metadata"] = json.loads(metadata)
    elif not metadata:
        record["metadata"] = {}
    return record


def get_worker_state_summary() -> dict:
    from app.services.queue_provider import get_queue_provider

    frame = get_worker_state()
    leases = get_queue_provider().lease_state()
    return {
        "workers": len(frame),
        "healthy_workers": int((frame["status"] == "healthy").sum()) if not frame.empty else 0,
        "degraded_workers": int((frame["status"] != "healthy").sum()) if not frame.empty else 0,
        "active_leases": len(leases),
    }


def _worker_state_table_exists(conn) -> bool:
    try:
        row = execute(
            conn,
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'worker_state'",
        ).fetchone()
        return row is not None
    except Exception:
        try:
            row = execute(
                conn,
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_name = 'worker_state'
                LIMIT 1
                """,
            ).fetchone()
            return row is not None
        except Exception:
            return False
