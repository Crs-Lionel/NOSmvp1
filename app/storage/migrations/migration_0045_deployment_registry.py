"""Migration 0045 — deployment registry + node certificates.

node_certificates: stores the cryptographic identity of this NOS node.
deployment_registry: tracks version, environment, hub, and status of
                     every known NOS deployment (self + known peers).
telemetry_snapshots: point-in-time health snapshots from registered nodes.
"""


def apply(cursor) -> None:
    # ── Node certificates (3.1 Mandatory — identity foundation) ──────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS node_certificates (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id         TEXT NOT NULL UNIQUE,
            cert_pem        TEXT NOT NULL DEFAULT '',
            private_key_pem TEXT NOT NULL DEFAULT '',
            issued_at       TEXT NOT NULL,
            expires_at      TEXT NOT NULL,
            environment     TEXT NOT NULL DEFAULT 'cloud',
            active          INTEGER NOT NULL DEFAULT 1,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)
    _idx(cursor, "idx_node_certs_active", "node_certificates", "active, expires_at")

    # ── Deployment registry ───────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deployment_registry (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id         TEXT NOT NULL UNIQUE,
            node_name       TEXT,
            environment     TEXT NOT NULL DEFAULT 'cloud',
            nos_version     TEXT,
            schema_version  INTEGER,
            hub_url         TEXT,
            hub_node_id     TEXT,
            status          TEXT NOT NULL DEFAULT 'unknown',
            trust_tier      INTEGER NOT NULL DEFAULT 1,
            registered_at   TEXT NOT NULL,
            last_seen       TEXT,
            last_version    TEXT,
            cert_fingerprint TEXT,
            tenant_id       TEXT NOT NULL DEFAULT 'default',
            metadata        TEXT
        )
    """)
    _idx(cursor, "idx_deploy_reg_node",   "deployment_registry", "node_id")
    _idx(cursor, "idx_deploy_reg_status", "deployment_registry", "status, last_seen")
    _idx(cursor, "idx_deploy_reg_hub",    "deployment_registry", "hub_node_id")

    # ── Telemetry snapshots ───────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS telemetry_snapshots (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id         TEXT NOT NULL,
            snapshot_type   TEXT NOT NULL DEFAULT 'heartbeat',
            nos_version     TEXT,
            schema_version  INTEGER,
            status          TEXT,
            active_workers  INTEGER,
            queue_depth     INTEGER,
            cpu_pct         REAL,
            mem_mb          REAL,
            uptime_seconds  INTEGER,
            error_count     INTEGER,
            metadata        TEXT,
            recorded_at     TEXT NOT NULL
        )
    """)
    _idx(cursor, "idx_telemetry_node_time", "telemetry_snapshots", "node_id, recorded_at DESC")

    # ── Upgrade operations log ────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS upgrade_operations (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            operation_id    TEXT NOT NULL UNIQUE,
            node_id         TEXT NOT NULL,
            operation_type  TEXT NOT NULL,
            from_version    TEXT,
            to_version      TEXT,
            initiated_by    TEXT NOT NULL DEFAULT 'control_plane',
            status          TEXT NOT NULL DEFAULT 'pending',
            started_at      TEXT,
            completed_at    TEXT,
            error_detail    TEXT,
            rollback_of     TEXT,
            created_at      TEXT NOT NULL
        )
    """)
    _idx(cursor, "idx_upgrade_ops_node",   "upgrade_operations", "node_id, created_at DESC")
    _idx(cursor, "idx_upgrade_ops_status", "upgrade_operations", "status, created_at DESC")


def _idx(cursor, name: str, table: str, cols: str) -> None:
    try:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
    except Exception:
        pass
