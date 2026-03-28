"""Migration 0031 - Tenant isolation for shared analytics tables."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    _tenantize_entities(cursor)
    _tenantize_source_reliability(cursor)
    _ensure_tenant_column(cursor, "entity_mentions")
    _ensure_tenant_column(cursor, "nti_scores")

    _backfill_default(cursor, "entity_mentions")
    _backfill_default(cursor, "nti_scores")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_tenant ON entities (tenant_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_entities_tenant_entity ON entities (tenant_id, entity_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entity_mentions_tenant ON entity_mentions (tenant_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_source_reliability_tenant ON source_reliability (tenant_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_source_reliability_tenant_source ON source_reliability (tenant_id, source)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_nti_scores_tenant ON nti_scores (tenant_id)")


def _ensure_tenant_column(cursor, table_name: str) -> None:
    try:
        rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
        exists = any(row[1] == "tenant_id" for row in rows)
        if not exists:
            cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
            )
        return
    except Exception:
        pass

    cursor.execute(
        f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
    )


def _backfill_default(cursor, table_name: str) -> None:
    try:
        cursor.execute(
            f"UPDATE {table_name} SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
            (DEFAULT_TENANT_ID,),
        )
    except Exception:
        cursor.execute(
            f"UPDATE {table_name} SET tenant_id = '{DEFAULT_TENANT_ID}' WHERE tenant_id IS NULL OR tenant_id = ''"
        )


def _tenantize_entities(cursor) -> None:
    rows = cursor.execute("PRAGMA table_info(entities)").fetchall()
    columns = [row[1] for row in rows]
    if "entity_id" in columns and "tenant_id" in columns:
        return

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS entities_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_id        TEXT NOT NULL,
            name             TEXT NOT NULL,
            name_normalized  TEXT NOT NULL,
            entity_type      TEXT NOT NULL,
            first_seen       TEXT,
            last_seen        TEXT,
            mention_count    INTEGER NOT NULL DEFAULT 0,
            tenant_id        TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
        )
        """
    )
    if "entity_id" in columns:
        cursor.execute(
            """
            INSERT INTO entities_new (entity_id, name, name_normalized, entity_type, first_seen, last_seen, mention_count, tenant_id)
            SELECT entity_id, name, name_normalized, entity_type, first_seen, last_seen, mention_count,
                   COALESCE(NULLIF(tenant_id, ''), ?)
            FROM entities
            """,
            (DEFAULT_TENANT_ID,),
        )
    else:
        cursor.execute(
            """
            INSERT INTO entities_new (entity_id, name, name_normalized, entity_type, first_seen, last_seen, mention_count, tenant_id)
            SELECT id, name, name_normalized, entity_type, first_seen, last_seen, mention_count, ?
            FROM entities
            """,
            (DEFAULT_TENANT_ID,),
        )
    cursor.execute("DROP TABLE entities")
    cursor.execute("ALTER TABLE entities_new RENAME TO entities")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_type ON entities (entity_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_name ON entities (name_normalized)")


def _tenantize_source_reliability(cursor) -> None:
    rows = cursor.execute("PRAGMA table_info(source_reliability)").fetchall()
    columns = [row[1] for row in rows]
    if "tenant_id" in columns:
        return

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS source_reliability_new (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            source            TEXT NOT NULL,
            total_published   INTEGER NOT NULL DEFAULT 0,
            corroborated      INTEGER NOT NULL DEFAULT 0,
            contradicted      INTEGER NOT NULL DEFAULT 0,
            reliability_score REAL NOT NULL DEFAULT 0.5,
            reliability_tier  TEXT NOT NULL DEFAULT 'UNKNOWN',
            avg_amplification REAL,
            updated_at        TEXT NOT NULL,
            tenant_id         TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
        )
        """
    )
    cursor.execute(
        """
        INSERT INTO source_reliability_new
        (source, total_published, corroborated, contradicted, reliability_score, reliability_tier, avg_amplification, updated_at, tenant_id)
        SELECT source, total_published, corroborated, contradicted, reliability_score, reliability_tier, avg_amplification, updated_at, ?
        FROM source_reliability
        """,
        (DEFAULT_TENANT_ID,),
    )
    cursor.execute("DROP TABLE source_reliability")
    cursor.execute("ALTER TABLE source_reliability_new RENAME TO source_reliability")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_source_reliability_tier ON source_reliability (reliability_tier)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_source_reliability_score ON source_reliability (reliability_score)")
