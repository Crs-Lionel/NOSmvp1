"""Database connection provider.

- SQLite: thread-local single connection (SQLite does not support pooling).
- Postgres: psycopg ConnectionPool shared across threads, sized by
  DB_POOL_MIN_SIZE / DB_POOL_MAX_SIZE settings.

Usage
-----
    from app.storage.db_provider import connect, close_pool

    conn = connect()        # returns a connection (pooled for PG, direct for SQLite)
    conn.close()            # returns to pool for PG; closes for SQLite
    close_pool()            # call at process exit to drain the PG pool
"""
import atexit
import sqlite3
from typing import Any

from app.config import settings as settings_module


# ── Postgres connection pool (lazy-initialised) ────────────────────────────────
_pg_pool: Any = None  # psycopg_pool.ConnectionPool | None


def _get_pg_pool():
    """Return the shared Postgres ConnectionPool, creating it on first call."""
    global _pg_pool
    if _pg_pool is not None:
        return _pg_pool

    try:
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "DATABASE_BACKEND=postgres requires psycopg[pool]. "
            "Run: pip install 'psycopg[binary,pool]'"
        ) from exc

    settings = settings_module.get_settings()
    _pg_pool = ConnectionPool(
        conninfo=settings.database_url,
        min_size=settings.db_pool_min_size,
        max_size=settings.db_pool_max_size,
        kwargs={
            "row_factory": dict_row,
            "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
        },
        open=True,
    )
    atexit.register(close_pool)
    return _pg_pool


def close_pool() -> None:
    """Drain and close the Postgres connection pool (idempotent)."""
    global _pg_pool
    if _pg_pool is not None:
        try:
            _pg_pool.close()
        except Exception:
            pass
        _pg_pool = None


def connect():
    """Return a database connection.

    - Postgres: leases a connection from the shared pool.
      Call ``conn.close()`` to return it to the pool.
    - SQLite: opens a direct connection with WAL mode and busy timeout.
      The caller is responsible for closing it.
    """
    settings = settings_module.get_settings()

    if settings.database_backend == "sqlite":
        connection = sqlite3.connect(
            settings.database_path,
            check_same_thread=False,
            timeout=max(settings.db_statement_timeout_ms / 1000, 1),
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(f"PRAGMA busy_timeout = {settings.db_statement_timeout_ms}")
        return connection

    if settings.database_backend == "postgres":
        pool = _get_pg_pool()
        return pool.getconn()

    raise RuntimeError(f"Unsupported database backend: {settings.database_backend}")


def return_connection(conn) -> None:
    """Return a connection to the pool (Postgres) or close it (SQLite)."""
    settings = settings_module.get_settings()
    if settings.database_backend == "postgres" and _pg_pool is not None:
        try:
            _pg_pool.putconn(conn)
        except Exception:
            pass
    elif settings.database_backend == "sqlite":
        try:
            conn.close()
        except Exception:
            pass
