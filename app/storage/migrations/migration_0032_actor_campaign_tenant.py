"""Migration 0032 - Tenant isolation for actor and campaign tables."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    _tenantize_actor_identities(cursor)
    _ensure_tenant_column(cursor, "actor_narrative_links")
    _tenantize_campaign_profiles(cursor)

    _backfill_default(cursor, "actor_narrative_links")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actor_identities_tenant ON actor_identities (tenant_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_actor_identities_tenant_name ON actor_identities (tenant_id, canonical_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actor_narrative_links_tenant ON actor_narrative_links (tenant_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_campaign_profiles_tenant ON campaign_profiles (tenant_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_campaign_profiles_tenant_campaign ON campaign_profiles (tenant_id, campaign_id)")


def _ensure_tenant_column(cursor, table_name: str) -> None:
    rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    exists = any(row[1] == "tenant_id" for row in rows)
    if not exists:
        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
        )


def _backfill_default(cursor, table_name: str) -> None:
    cursor.execute(
        f"UPDATE {table_name} SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
        (DEFAULT_TENANT_ID,),
    )


def _tenantize_actor_identities(cursor) -> None:
    rows = cursor.execute("PRAGMA table_info(actor_identities)").fetchall()
    columns = [row[1] for row in rows]
    if "tenant_id" in columns and _has_composite_unique(cursor, "actor_identities", "idx_actor_identities_tenant_name"):
        return

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS actor_identities_new (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_name  TEXT NOT NULL,
            aliases         TEXT DEFAULT '[]',
            platforms       TEXT DEFAULT '[]',
            first_seen      TEXT NOT NULL,
            last_seen       TEXT NOT NULL,
            narrative_count INTEGER NOT NULL DEFAULT 0,
            cib_count       INTEGER NOT NULL DEFAULT 0,
            risk_score      REAL NOT NULL DEFAULT 0.0,
            risk_tier       TEXT NOT NULL DEFAULT 'LOW',
            notes           TEXT DEFAULT '',
            tenant_id       TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
        )
        """
    )
    cursor.execute(
        """
        INSERT INTO actor_identities_new
        (canonical_name, aliases, platforms, first_seen, last_seen, narrative_count, cib_count, risk_score, risk_tier, notes, tenant_id)
        SELECT canonical_name, aliases, platforms, first_seen, last_seen, narrative_count, cib_count, risk_score, risk_tier, notes, ?
        FROM actor_identities
        """,
        (DEFAULT_TENANT_ID,),
    )
    cursor.execute("DROP TABLE actor_identities")
    cursor.execute("ALTER TABLE actor_identities_new RENAME TO actor_identities")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actor_identities_canonical ON actor_identities (canonical_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_actor_identities_risk ON actor_identities (risk_score DESC)")


def _tenantize_campaign_profiles(cursor) -> None:
    rows = cursor.execute("PRAGMA table_info(campaign_profiles)").fetchall()
    columns = [row[1] for row in rows]
    if "tenant_id" in columns and _has_composite_unique(cursor, "campaign_profiles", "idx_campaign_profiles_tenant_campaign"):
        return

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS campaign_profiles_new (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id           TEXT NOT NULL,
            title                 TEXT NOT NULL DEFAULT '',
            status                TEXT NOT NULL DEFAULT 'EMERGING',
            risk_score            REAL NOT NULL DEFAULT 0.0,
            risk_tier             TEXT NOT NULL DEFAULT 'LOW',
            narrative_count       INTEGER NOT NULL DEFAULT 1,
            actor_fingerprint     TEXT DEFAULT '',
            top_actors            TEXT DEFAULT '[]',
            platforms             TEXT DEFAULT '[]',
            first_seen            TEXT NOT NULL,
            last_seen             TEXT NOT NULL,
            run_intervals_hours   TEXT DEFAULT '[]',
            predicted_next_peak   TEXT,
            attribution           TEXT DEFAULT '',
            updated_at            TEXT NOT NULL,
            tenant_id             TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
        )
        """
    )
    cursor.execute(
        """
        INSERT INTO campaign_profiles_new
        (campaign_id, title, status, risk_score, risk_tier, narrative_count, actor_fingerprint,
         top_actors, platforms, first_seen, last_seen, run_intervals_hours, predicted_next_peak,
         attribution, updated_at, tenant_id)
        SELECT campaign_id, title, status, risk_score, risk_tier, narrative_count, actor_fingerprint,
               top_actors, platforms, first_seen, last_seen, run_intervals_hours, predicted_next_peak,
               attribution, updated_at, ?
        FROM campaign_profiles
        """,
        (DEFAULT_TENANT_ID,),
    )
    cursor.execute("DROP TABLE campaign_profiles")
    cursor.execute("ALTER TABLE campaign_profiles_new RENAME TO campaign_profiles")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_campaign_status ON campaign_profiles (status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_campaign_risk ON campaign_profiles (risk_score DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_campaign_last_seen ON campaign_profiles (last_seen DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_campaign_tier ON campaign_profiles (risk_tier)")


def _has_composite_unique(cursor, table_name: str, index_name: str) -> bool:
    indexes = cursor.execute(f"PRAGMA index_list({table_name})").fetchall()
    return any(row[1] == index_name for row in indexes)
