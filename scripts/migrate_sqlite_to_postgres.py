"""Copy a Narrative-OS SQLite dataset into Postgres in batches.

Usage:
    python scripts/migrate_sqlite_to_postgres.py \
        --sqlite-path narratives.db \
        --postgres-url postgresql://user:pass@localhost:5432/narrative_os

This script assumes the target Postgres database already has the Narrative-OS
schema available. It copies all tables present in both databases, backfills
NULL tenant_id values to the default tenant, and validates row counts.
"""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Iterable

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"
SKIP_TABLES = {"schema_meta"}


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migrate Narrative-OS data from SQLite to Postgres.")
    parser.add_argument("--sqlite-path", required=True, help="Path to the source SQLite database file.")
    parser.add_argument("--postgres-url", required=True, help="Postgres connection URL.")
    parser.add_argument("--batch-size", type=int, default=500, help="Rows to copy per batch.")
    parser.add_argument(
        "--truncate-target",
        action="store_true",
        help="Truncate shared target tables before copying.",
    )
    return parser.parse_args()


def _sqlite_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type='table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()
    return [row[0] for row in rows if row[0] not in SKIP_TABLES]


def _postgres_tables(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            """
        )
        return {row[0] for row in cur.fetchall()}


def _columns(conn, table: str, *, sqlite_backend: bool) -> list[str]:
    if sqlite_backend:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return [row[1] for row in rows]

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position
            """,
            (table,),
        )
        return [row[0] for row in cur.fetchall()]


def _count_rows(conn, table: str, *, sqlite_backend: bool) -> int:
    if sqlite_backend:
        row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0]) if row else 0

    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        row = cur.fetchone()
        return int(row[0]) if row else 0


def _iter_sqlite_rows(conn: sqlite3.Connection, table: str, columns: list[str], batch_size: int) -> Iterable[list[tuple]]:
    offset = 0
    column_sql = ", ".join(columns)
    while True:
        rows = conn.execute(
            f"SELECT {column_sql} FROM {table} LIMIT ? OFFSET ?",
            (batch_size, offset),
        ).fetchall()
        if not rows:
            return
        yield [tuple(row) for row in rows]
        offset += batch_size


def _backfill_tenant(columns: list[str], rows: list[tuple]) -> list[tuple]:
    if "tenant_id" not in columns:
        return rows
    index = columns.index("tenant_id")
    updated = []
    for row in rows:
        row_list = list(row)
        if row_list[index] in (None, ""):
            row_list[index] = DEFAULT_TENANT_ID
        updated.append(tuple(row_list))
    return updated


def _copy_table(sqlite_conn: sqlite3.Connection, pg_conn, table: str, batch_size: int, truncate_target: bool) -> tuple[int, int]:
    sqlite_columns = _columns(sqlite_conn, table, sqlite_backend=True)
    postgres_columns = _columns(pg_conn, table, sqlite_backend=False)
    shared_columns = [column for column in sqlite_columns if column in postgres_columns]
    if not shared_columns:
        return 0, 0

    if truncate_target:
        with pg_conn.cursor() as cur:
            cur.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
        pg_conn.commit()

    placeholders = ", ".join(["%s"] * len(shared_columns))
    columns_sql = ", ".join(shared_columns)
    insert_sql = f"INSERT INTO {table} ({columns_sql}) VALUES ({placeholders})"

    copied = 0
    for batch in _iter_sqlite_rows(sqlite_conn, table, shared_columns, batch_size):
        hydrated = _backfill_tenant(shared_columns, batch)
        with pg_conn.cursor() as cur:
            cur.executemany(insert_sql, hydrated)
        pg_conn.commit()
        copied += len(hydrated)

    source_count = _count_rows(sqlite_conn, table, sqlite_backend=True)
    target_count = _count_rows(pg_conn, table, sqlite_backend=False)
    return copied, min(source_count, target_count)


def main() -> int:
    args = _parse_args()

    sqlite_conn = sqlite3.connect(args.sqlite_path)
    sqlite_conn.row_factory = sqlite3.Row

    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "psycopg is required for Postgres migration. Install psycopg[binary] first."
        ) from exc

    pg_conn = psycopg.connect(args.postgres_url)

    try:
        sqlite_tables = _sqlite_tables(sqlite_conn)
        postgres_tables = _postgres_tables(pg_conn)
        shared_tables = [table for table in sqlite_tables if table in postgres_tables]

        if not shared_tables:
            raise RuntimeError("No shared tables found between SQLite and Postgres.")

        summary: list[tuple[str, int, int]] = []
        for table in shared_tables:
            copied, target_count = _copy_table(
                sqlite_conn,
                pg_conn,
                table,
                args.batch_size,
                args.truncate_target,
            )
            source_count = _count_rows(sqlite_conn, table, sqlite_backend=True)
            if target_count < source_count:
                raise RuntimeError(
                    f"Row count mismatch for {table}: source={source_count} target={target_count}"
                )
            summary.append((table, copied, target_count))

        print("SQLite -> Postgres migration completed successfully.")
        for table, copied, target_count in summary:
            print(f"  {table}: copied={copied} target_rows={target_count}")
        return 0
    finally:
        sqlite_conn.close()
        pg_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
