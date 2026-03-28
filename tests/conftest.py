import gc
import re
import sqlite3

import pytest


class _DateStr(str):
    """str subclass that exposes .isoformat() → self.

    Lets production code do ``r[n].isoformat()`` on values returned from
    SQLite (which stores datetimes as TEXT) without breaking.
    """

    def isoformat(self):  # noqa: D102
        return str(self)


class PGCompatCursor:
    """Wrap a sqlite3 cursor to accept Postgres-style SQL (%s, ::cast, ILIKE, NULLS LAST/FIRST).

    Allows ontology modules written for Postgres to run against an in-memory
    SQLite DB in unit tests without modifying production code.
    """

    _CAST_RE = re.compile(r"::\w+")
    _NULLS_RE = re.compile(r"\bNULLS\s+(LAST|FIRST)\b", re.IGNORECASE)
    _ILIKE_RE = re.compile(r"\bILIKE\b", re.IGNORECASE)
    _INTERVAL_RE = re.compile(r"NOW\(\)\s*-\s*INTERVAL\s+'[^']*'", re.IGNORECASE)
    # Replace Postgres jsonb aggregation subqueries in ON CONFLICT SET with EXCLUDED reference
    # e.g. "col = (SELECT jsonb_agg(...) FROM jsonb_array_elements_text(...)...)" → "col = EXCLUDED.col"
    _JSONB_AGG_BLOCK_RE = re.compile(
        r"(\w+)\s*=\s*\(\s*SELECT\s+jsonb_agg\b[^)]+\)\s+FROM\s+jsonb_array_elements_text"
        r"\s*\([^)]+\)\s+AS\s+\w+\s*\)",
        re.IGNORECASE | re.DOTALL,
    )

    def __init__(self, cursor, connection=None):
        self._cur = cursor
        self.connection = connection or (cursor.connection if hasattr(cursor, "connection") else None)

    def _adapt(self, sql, params):
        sql2 = sql.replace("%s", "?")
        sql2 = self._CAST_RE.sub("", sql2)
        sql2 = self._NULLS_RE.sub("", sql2)
        sql2 = self._ILIKE_RE.sub("LIKE", sql2)
        sql2 = self._INTERVAL_RE.sub("datetime('now', '-72 hours')", sql2)
        sql2 = self._JSONB_AGG_BLOCK_RE.sub(lambda m: f"{m.group(1)} = EXCLUDED.{m.group(1)}", sql2)
        return sql2, params

    def execute(self, sql, params=()):
        sql2, params2 = self._adapt(sql, params)
        try:
            return self._cur.execute(sql2, params2)
        except sqlite3.OperationalError:
            # Last resort: strip any remaining Postgres-only clause and retry bare
            raise

    def executemany(self, sql, seq_of_params):
        sql2, _ = self._adapt(sql, ())
        return self._cur.executemany(sql2, seq_of_params)

    @staticmethod
    def _wrap(row):
        """Return row as a list, wrapping str values in _DateStr for .isoformat() compat."""
        if row is None:
            return None
        return [_DateStr(v) if isinstance(v, str) else v for v in row]

    def fetchone(self):
        return self._wrap(self._cur.fetchone())

    def fetchall(self):
        rows = self._cur.fetchall()
        return [self._wrap(r) for r in rows] if rows else []

    @property
    def lastrowid(self):
        return self._cur.lastrowid

    @property
    def rowcount(self):
        return self._cur.rowcount


def make_pgcompat_db():
    """Create an in-memory SQLite connection whose .cursor() returns PGCompatCursor instances."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    original_cursor = conn.cursor

    def _compat_cursor():
        return PGCompatCursor(original_cursor(), connection=conn)

    conn.cursor = _compat_cursor
    return conn


@pytest.fixture(autouse=True)
def cleanup_runtime_state():
    yield
    try:
        from app.config import settings as settings_module
        settings_module.get_settings.cache_clear()
    except Exception:
        pass

    try:
        from app.storage import database as database_module
        database_module.close_all_connections()
    except Exception:
        pass

    # Force garbage collection so that SQLite connections opened via
    # db_provider.connect() (not tracked in _all_connections) are finalized.
    # This is critical on Windows where open file handles block tmp_path cleanup.
    gc.collect()
