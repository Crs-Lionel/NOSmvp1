import pandas as pd

from app.config import settings as settings_module
from app.services.tracing import trace_span


def get_backend() -> str:
    return settings_module.get_settings().database_backend


def is_postgres() -> bool:
    return get_backend() == "postgres"


def render_query(query: str) -> str:
    if not is_postgres():
        return query

    placeholder_count = query.count("?")
    if placeholder_count == 0:
        return query

    parts = query.split("?")
    rebuilt = [parts[0]]
    for index, part in enumerate(parts[1:], start=1):
        rebuilt.append(f"%s{part}")
    return "".join(rebuilt)


def execute(connection_or_cursor, query: str, params=()):
    with trace_span("db.execute"):
        return connection_or_cursor.execute(render_query(query), params)


def read_sql_query(query: str, conn, params=()):
    if not is_postgres():
        with trace_span("db.read_sql_query"):
            return pd.read_sql_query(render_query(query), conn, params=params)

    with trace_span("db.read_sql_query"):
        cursor = conn.cursor()
        cursor.execute(render_query(query), params)
        rows = cursor.fetchall()
        columns = [description[0] for description in cursor.description] if cursor.description else []
        normalized_rows = [dict(row) if not isinstance(row, dict) else row for row in rows]
        return pd.DataFrame(normalized_rows, columns=columns)


def scalar(row, key=None, index=0):
    if row is None:
        return None
    if key is not None:
        try:
            return row[key]
        except Exception:
            pass
    try:
        return row[index]
    except Exception:
        return next(iter(row.values()))


def upsert_schema_version_sql() -> str:
    if is_postgres():
        return """
        INSERT INTO schema_meta (key, value)
        VALUES ('schema_version', %s)
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """

    return """
        INSERT INTO schema_meta (key, value)
        VALUES ('schema_version', ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """
