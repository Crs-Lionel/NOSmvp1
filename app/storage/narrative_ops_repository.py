import json
from datetime import datetime, timezone

import pandas as pd

from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar
from app.services.tenant_context import get_tenant_id, tenant_clause


def create_narrative_record(
    *,
    label: str,
    posts: list[str],
    actors: list[str] | None = None,
    risk_level: str | None = None,
    velocity: float | int | None = None,
) -> int:
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO generated_narratives
        (label, posts_json, actors_json, risk_level, velocity, created_at, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            label,
            json.dumps(posts),
            json.dumps(actors or []),
            risk_level,
            None if velocity is None else str(velocity),
            datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()
    row = execute(conn, "SELECT last_insert_rowid() AS id").fetchone()
    return scalar(row, "id") or scalar(row)


def create_response_record(
    *,
    narrative_id: int,
    response_text: str,
    status: str = "generated",
) -> int:
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO generated_responses
        (narrative_id, response_text, status, created_at, tenant_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            narrative_id,
            response_text,
            status,
            datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()
    row = execute(conn, "SELECT last_insert_rowid() AS id").fetchone()
    return scalar(row, "id") or scalar(row)


def create_deployment_record(
    *,
    narrative_id: int,
    response_id: int,
    channel: str,
    deployment_status: str = "logged",
) -> int:
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO response_deployments
        (narrative_id, response_id, channel, deployment_status, created_at, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            narrative_id,
            response_id,
            channel,
            deployment_status,
            datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()
    row = execute(conn, "SELECT last_insert_rowid() AS id").fetchone()
    return scalar(row, "id") or scalar(row)


def list_generated_narratives(limit: int = 50, offset: int = 0) -> tuple[pd.DataFrame, int]:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    frame = read_sql_query(
        f"""
        SELECT id, label, posts_json, actors_json, risk_level, velocity, created_at
        FROM generated_narratives
        WHERE {t_clause}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        conn,
        params=(*t_params, limit, offset),
    )
    total = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM generated_narratives WHERE {t_clause}",
        t_params,
    ).fetchone()
    return _decode_json_columns(frame, ["posts_json", "actors_json"]), scalar(total, "total") or 0


def get_generated_narrative(narrative_id: int) -> dict | None:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    row = execute(
        conn,
        f"""
        SELECT id, label, posts_json, actors_json, risk_level, velocity, created_at
        FROM generated_narratives
        WHERE id = ? AND {t_clause}
        LIMIT 1
        """,
        (narrative_id, *t_params),
    ).fetchone()
    if row is None:
        return None

    narrative = dict(row)
    for column in ("posts_json", "actors_json"):
        value = narrative.get(column)
        if isinstance(value, str) and value:
            narrative[column] = json.loads(value)
        elif value is None:
            narrative[column] = []
    return narrative


def get_latest_nti_score(narrative_id: int) -> dict | None:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    row = execute(
        conn,
        f"""
        SELECT nti_score, confidence, tier, drivers, missing_signals, computed_at
        FROM nti_scores
        WHERE narrative_id = ? AND {t_clause}
        ORDER BY computed_at DESC
        LIMIT 1
        """,
        (str(narrative_id), *t_params),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    for column in ("drivers", "missing_signals"):
        value = result.get(column)
        if isinstance(value, str) and value:
            result[column] = json.loads(value)
        elif value is None:
            result[column] = []
    return result


def get_narrative_lifecycle_history(narrative_id: int) -> list[dict]:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    rows = execute(
        conn,
        f"""
        SELECT from_state, to_state, trigger, velocity, post_count, nti_score, created_at
        FROM lifecycle_transitions
        WHERE narrative_id = ? AND {t_clause}
        ORDER BY created_at ASC
        """,
        (narrative_id, *t_params),
    ).fetchall()
    return [dict(row) for row in rows]


def list_generated_responses(limit: int = 50, offset: int = 0) -> tuple[pd.DataFrame, int]:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    frame = read_sql_query(
        f"""
        SELECT id, narrative_id, response_text, status, created_at
        FROM generated_responses
        WHERE {t_clause}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        conn,
        params=(*t_params, limit, offset),
    )
    total = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM generated_responses WHERE {t_clause}",
        t_params,
    ).fetchone()
    return frame, scalar(total, "total") or 0


def list_response_deployments(limit: int = 50, offset: int = 0) -> tuple[pd.DataFrame, int]:
    conn = get_connection()
    t_clause, t_params = tenant_clause()
    frame = read_sql_query(
        f"""
        SELECT id, narrative_id, response_id, channel, deployment_status, created_at
        FROM response_deployments
        WHERE {t_clause}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        conn,
        params=(*t_params, limit, offset),
    )
    total = execute(
        conn,
        f"SELECT COUNT(*) AS total FROM response_deployments WHERE {t_clause}",
        t_params,
    ).fetchone()
    return frame, scalar(total, "total") or 0


def _decode_json_columns(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    if frame.empty:
        return frame
    for column in columns:
        if column in frame.columns:
            frame[column] = frame[column].apply(
                lambda value: json.loads(value) if isinstance(value, str) and value else []
            )
    return frame
