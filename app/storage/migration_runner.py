from app.storage.postgres_schema import bootstrap_postgres_schema
from app.storage.sql_backend import execute, scalar, upsert_schema_version_sql
from app.storage.migrations import LATEST_SCHEMA_VERSION, MIGRATIONS
from app.storage.sql_backend import is_postgres


def ensure_schema_meta(cursor):
    execute(cursor, """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)
""")


def get_schema_version(cursor):
    if is_postgres():
        row = execute(
            cursor,
            "SELECT value FROM schema_meta WHERE key = ?",
            ("schema_version",),
        ).fetchone()
        if row is None:
            return 0
        return int(scalar(row, "value"))

    ensure_schema_meta(cursor)
    row = execute(cursor, "SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    if row is None:
        return 0
    return int(scalar(row))


def set_schema_version(cursor, version):
    execute(cursor, upsert_schema_version_sql(), (str(version),))


def run_migrations(cursor):
    if is_postgres():
        bootstrap_postgres_schema(cursor, execute)
        return LATEST_SCHEMA_VERSION

    current_version = get_schema_version(cursor)

    for version in sorted(MIGRATIONS):
        if version <= current_version:
            continue
        try:
            MIGRATIONS[version](cursor)
            set_schema_version(cursor, version)
        except Exception as exc:
            # SQLite doesn't support all PostgreSQL DDL (IF NOT EXISTS on ALTER,
            # partial indexes, JSONB, etc.). Skip and continue — the core schema
            # from migration_0001 is sufficient for local SQLite development.
            import warnings
            warnings.warn(
                f"Migration {version:04d} skipped on SQLite: {exc}",
                stacklevel=2,
            )

    return LATEST_SCHEMA_VERSION
