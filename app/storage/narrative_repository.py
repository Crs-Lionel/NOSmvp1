import pandas as pd

from app.storage.database import get_connection
from app.storage.sql_backend import read_sql_query, scalar
from app.services.tenant_context import tenant_clause


def _build_activity_query(*, classified: bool | None = None, source: str | None = None, storage_table: str | None = None):
    clauses = []
    params: list = []

    # Tenant isolation — no-op when MULTI_TENANT=false
    t_clause, t_params = tenant_clause()
    clauses.append(t_clause)
    params.extend(t_params)

    if classified is True:
        clauses.append("analysis IS NOT NULL")
    elif classified is False:
        clauses.append("analysis IS NULL")

    if source:
        clauses.append("source = ?")
        params.append(source)

    if storage_table:
        clauses.append("storage_table = ?")
        params.append(storage_table)

    where_clause = f"WHERE {' AND '.join(clauses)}"
    return where_clause, tuple(params)


def _fetch_activity(query: str, count_query: str, params: tuple, limit: int | None, offset: int):
    conn = get_connection()
    paged_query = f"{query} LIMIT {int(limit)} OFFSET {int(offset)}" if limit is not None else query
    frame = read_sql_query(paged_query, conn, params=params)
    total_row = conn.execute(count_query, params).fetchone()
    total = scalar(total_row) or 0
    return frame, total


def get_activity_frame(
    limit: int | None = None,
    offset: int = 0,
    source: str | None = None,
    storage_table: str | None = None,
) -> tuple[pd.DataFrame, int]:
    where_clause, params = _build_activity_query(source=source, storage_table=storage_table)
    query = f"""
    SELECT *
    FROM activity_stream
    {where_clause}
    ORDER BY created_at DESC
    """
    count_query = f"SELECT COUNT(*) FROM activity_stream {where_clause}"
    return _fetch_activity(query, count_query, params, limit, offset)


def get_activity_texts(limit: int | None = None) -> list[str]:
    df, _ = get_activity_frame(limit=limit)
    if df.empty:
        return []

    texts = []
    for _, row in df.iterrows():
        parts = [row.get("title"), row.get("content")]
        text = " ".join(part.strip() for part in parts if isinstance(part, str) and part.strip())
        if text:
            texts.append(text)

    return texts


def get_unclassified_activity(
    limit: int | None = None,
    offset: int = 0,
    source: str | None = None,
) -> tuple[pd.DataFrame, int]:
    where_clause, params = _build_activity_query(classified=False, source=source)
    query = f"""
    SELECT *
    FROM activity_stream
    {where_clause}
    ORDER BY created_at DESC
    """
    count_query = f"SELECT COUNT(*) FROM activity_stream {where_clause}"
    return _fetch_activity(query, count_query, params, limit, offset)
