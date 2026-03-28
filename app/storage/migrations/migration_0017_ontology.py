"""Migration 0017 - Narrative Intelligence Ontology."""


def apply(cursor) -> None:
    if _is_sqlite_cursor(cursor):
        _apply_sqlite(cursor)
        return

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ont_actors (
            id              TEXT        PRIMARY KEY,
            canonical       TEXT        NOT NULL,
            aliases         JSONB       NOT NULL DEFAULT '[]',
            actor_type      TEXT        NOT NULL DEFAULT 'UNKNOWN',
            risk_score      REAL        NOT NULL DEFAULT 0.0,
            appearance_count INTEGER    NOT NULL DEFAULT 1,
            platforms       JSONB       NOT NULL DEFAULT '[]',
            metadata        JSONB       NOT NULL DEFAULT '{}',
            first_seen      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_seen       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_actors_risk ON ont_actors (risk_score DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_actors_type ON ont_actors (actor_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_actors_last_seen ON ont_actors (last_seen DESC)")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ont_narratives (
            id              TEXT        PRIMARY KEY,
            fingerprint     TEXT        NOT NULL,
            label           TEXT,
            risk_level      TEXT,
            nti_score       REAL,
            campaign_id     TEXT,
            platform_count  INTEGER     NOT NULL DEFAULT 0,
            post_count      INTEGER     NOT NULL DEFAULT 0,
            actor_ids       JSONB       NOT NULL DEFAULT '[]',
            metadata        JSONB       NOT NULL DEFAULT '{}',
            first_seen      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_seen       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_narratives_fingerprint ON ont_narratives (fingerprint)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_narratives_campaign ON ont_narratives (campaign_id) WHERE campaign_id IS NOT NULL")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_narratives_risk ON ont_narratives (nti_score DESC NULLS LAST)")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ont_relationships (
            id              SERIAL      PRIMARY KEY,
            from_id         TEXT        NOT NULL,
            from_type       TEXT        NOT NULL,
            to_id           TEXT        NOT NULL,
            to_type         TEXT        NOT NULL,
            rel_type        TEXT        NOT NULL,
            strength        REAL        NOT NULL DEFAULT 1.0,
            source          TEXT        NOT NULL,
            evidence        JSONB       NOT NULL DEFAULT '{}',
            observed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_rel_from ON ont_relationships (from_id, rel_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_rel_to ON ont_relationships (to_id, rel_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_rel_type ON ont_relationships (rel_type, strength DESC)")
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_ont_rel_unique ON ont_relationships (from_id, to_id, rel_type, source)"
    )


def rollback(cursor) -> None:
    cursor.execute("DROP TABLE IF EXISTS ont_relationships")
    cursor.execute("DROP TABLE IF EXISTS ont_narratives")
    cursor.execute("DROP TABLE IF EXISTS ont_actors")


def _is_sqlite_cursor(cursor) -> bool:
    try:
        cursor.execute("SELECT sqlite_version()")
        cursor.fetchone()
        return True
    except Exception:
        return False


def _apply_sqlite(cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ont_actors (
            id               TEXT PRIMARY KEY,
            canonical        TEXT NOT NULL,
            aliases          TEXT NOT NULL DEFAULT '[]',
            actor_type       TEXT NOT NULL DEFAULT 'UNKNOWN',
            risk_score       REAL NOT NULL DEFAULT 0.0,
            appearance_count INTEGER NOT NULL DEFAULT 1,
            platforms        TEXT NOT NULL DEFAULT '[]',
            metadata         TEXT NOT NULL DEFAULT '{}',
            first_seen       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_seen        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_actors_risk ON ont_actors (risk_score DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_actors_type ON ont_actors (actor_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_actors_last_seen ON ont_actors (last_seen DESC)")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ont_narratives (
            id              TEXT PRIMARY KEY,
            fingerprint     TEXT NOT NULL,
            label           TEXT,
            risk_level      TEXT,
            nti_score       REAL,
            campaign_id     TEXT,
            platform_count  INTEGER NOT NULL DEFAULT 0,
            post_count      INTEGER NOT NULL DEFAULT 0,
            actor_ids       TEXT NOT NULL DEFAULT '[]',
            metadata        TEXT NOT NULL DEFAULT '{}',
            first_seen      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_seen       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_narratives_fingerprint ON ont_narratives (fingerprint)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_narratives_campaign ON ont_narratives (campaign_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_narratives_risk ON ont_narratives (nti_score DESC)")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ont_relationships (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            from_id     TEXT NOT NULL,
            from_type   TEXT NOT NULL,
            to_id       TEXT NOT NULL,
            to_type     TEXT NOT NULL,
            rel_type    TEXT NOT NULL,
            strength    REAL NOT NULL DEFAULT 1.0,
            source      TEXT NOT NULL,
            evidence    TEXT NOT NULL DEFAULT '{}',
            observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_rel_from ON ont_relationships (from_id, rel_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_rel_to ON ont_relationships (to_id, rel_type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ont_rel_type ON ont_relationships (rel_type, strength DESC)")
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_ont_rel_unique ON ont_relationships (from_id, to_id, rel_type, source)"
    )
