"""Migration 0036 - Tenant isolation for NTI weight sets."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    _rebuild_sqlite_table(cursor)
    _ensure_postgres_tenant_column(cursor)
    _backfill_default(cursor)
    _create_indexes(cursor)


def _rebuild_sqlite_table(cursor) -> None:
    try:
        rows = cursor.execute("PRAGMA table_info(nti_weight_sets)").fetchall()
        if not rows:
            return

        cursor.execute("DROP TABLE IF EXISTS nti_weight_sets__tenant_new")
        cursor.execute(
            f"""
            CREATE TABLE nti_weight_sets__tenant_new (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL,
                weights     TEXT NOT NULL,
                notes       TEXT DEFAULT '',
                active      INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL,
                tenant_id   TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'
            )
            """
        )

        has_tenant = any(row[1] == "tenant_id" for row in rows)
        if has_tenant:
            cursor.execute(
                """
                INSERT INTO nti_weight_sets__tenant_new
                    (id, name, weights, notes, active, created_at, tenant_id)
                SELECT
                    id,
                    name,
                    weights,
                    COALESCE(notes, ''),
                    COALESCE(active, 0),
                    created_at,
                    COALESCE(NULLIF(tenant_id, ''), ?)
                FROM nti_weight_sets
                """,
                (DEFAULT_TENANT_ID,),
            )
        else:
            cursor.execute(
                """
                INSERT INTO nti_weight_sets__tenant_new
                    (id, name, weights, notes, active, created_at, tenant_id)
                SELECT
                    id,
                    name,
                    weights,
                    COALESCE(notes, ''),
                    COALESCE(active, 0),
                    created_at,
                    ?
                FROM nti_weight_sets
                """,
                (DEFAULT_TENANT_ID,),
            )

        cursor.execute("DROP TABLE nti_weight_sets")
        cursor.execute("ALTER TABLE nti_weight_sets__tenant_new RENAME TO nti_weight_sets")
        return
    except Exception:
        pass


def _ensure_postgres_tenant_column(cursor) -> None:
    try:
        cursor.execute(
            f"ALTER TABLE nti_weight_sets ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
        )
    except Exception:
        pass


def _backfill_default(cursor) -> None:
    try:
        cursor.execute(
            "UPDATE nti_weight_sets SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
            (DEFAULT_TENANT_ID,),
        )
    except Exception:
        try:
            cursor.execute(
                f"UPDATE nti_weight_sets SET tenant_id = '{DEFAULT_TENANT_ID}' WHERE tenant_id IS NULL OR tenant_id = ''"
            )
        except Exception:
            pass


def _create_indexes(cursor) -> None:
    try:
        cursor.execute("ALTER TABLE nti_weight_sets DROP CONSTRAINT IF EXISTS nti_weight_sets_name_key")
    except Exception:
        pass

    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_nti_weight_sets_tenant ON nti_weight_sets (tenant_id)"
        )
    except Exception:
        pass

    try:
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_nti_weight_sets_tenant_name "
            "ON nti_weight_sets (tenant_id, name)"
        )
    except Exception:
        pass

    try:
        cursor.execute("DROP INDEX IF EXISTS idx_nti_weight_sets_active")
    except Exception:
        pass

    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_nti_weight_sets_tenant_active "
            "ON nti_weight_sets (tenant_id, active)"
        )
    except Exception:
        pass
