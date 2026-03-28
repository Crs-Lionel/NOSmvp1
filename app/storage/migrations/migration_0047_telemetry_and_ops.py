"""Migration 0047 — expanded telemetry, operation lifecycle, and policy node state.

Changes:
  telemetry_snapshots:  new columns for service health, pipeline health,
                        and policy enforcement metrics.
  upgrade_operations:   new columns for execution lifecycle (running_at,
                        verified_version, node_acknowledged_at).
  policy_node_state:    new table tracking per-node policy acknowledgments
                        (enables drift detection).
"""


def apply(cursor) -> None:
    # ── Expand telemetry_snapshots with service + pipeline + policy metrics ───
    _add_col(cursor, "telemetry_snapshots", "api_healthy",           "INTEGER")
    _add_col(cursor, "telemetry_snapshots", "worker_healthy",        "INTEGER")
    _add_col(cursor, "telemetry_snapshots", "db_healthy",            "INTEGER")
    _add_col(cursor, "telemetry_snapshots", "pipeline_queue_depth",  "INTEGER")
    _add_col(cursor, "telemetry_snapshots", "pipeline_error_rate",   "REAL")
    _add_col(cursor, "telemetry_snapshots", "pipeline_latency_ms",   "REAL")
    _add_col(cursor, "telemetry_snapshots", "policy_denials",        "INTEGER")
    _add_col(cursor, "telemetry_snapshots", "policy_overrides",      "INTEGER")
    _add_col(cursor, "telemetry_snapshots", "policy_anomalies",      "INTEGER")

    # ── Expand upgrade_operations with execution lifecycle columns ────────────
    _add_col(cursor, "upgrade_operations", "running_at",             "TEXT")
    _add_col(cursor, "upgrade_operations", "verified_version",       "TEXT")
    _add_col(cursor, "upgrade_operations", "node_acknowledged_at",   "TEXT")

    # ── Policy node state (per-node acknowledgment + drift tracking) ──────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS policy_node_state (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id             TEXT NOT NULL,
            policy_type         TEXT NOT NULL,
            environment         TEXT NOT NULL DEFAULT 'all',
            assigned_policy_id  TEXT NOT NULL,
            acknowledged_policy_id TEXT,
            acknowledged_at     TEXT,
            delivery_attempts   INTEGER NOT NULL DEFAULT 0,
            last_attempt_at     TEXT,
            delivery_status     TEXT NOT NULL DEFAULT 'pending',
            tenant_id           TEXT NOT NULL DEFAULT 'default',
            updated_at          TEXT NOT NULL,
            UNIQUE(node_id, policy_type, environment, tenant_id)
        )
    """)
    _idx(cursor, "idx_pns_node",       "policy_node_state", "node_id, policy_type")
    _idx(cursor, "idx_pns_drift",      "policy_node_state",
         "assigned_policy_id, acknowledged_policy_id")
    _idx(cursor, "idx_pns_status",     "policy_node_state", "delivery_status, last_attempt_at")
    _idx(cursor, "idx_pns_tenant",     "policy_node_state", "tenant_id, policy_type")


def _add_col(cursor, table: str, col: str, col_type: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
    except Exception:
        pass  # Column already exists


def _idx(cursor, name: str, table: str, cols: str) -> None:
    try:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
    except Exception:
        pass
