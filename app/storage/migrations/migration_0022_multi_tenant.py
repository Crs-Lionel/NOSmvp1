"""Migration 0022 — Multi-Tenant Foundation.

Adds the tenant isolation layer required for enterprise and government deployments.

Strategy:
  - Add a `tenants` table to manage tenant accounts
  - Add `tenant_id` column to all core data tables with a DEFAULT pointing
    to the system default tenant ('00000000-0000-0000-0000-000000000001')
  - Add `api_keys` table linking keys to tenants and roles
  - All existing data is assigned to the default tenant automatically
  - No data is lost; single-tenant operation continues unchanged

This migration is additive only. Row-level security enforcement is implemented
in the application layer (app/services/tenant_context.py), not in the database,
to remain compatible with both SQLite (dev) and PostgreSQL (prod).

Tables modified:
  - narrative_events           + tenant_id
  - generated_narratives       + tenant_id
  - generated_responses        + tenant_id
  - actor_identities           + tenant_id
  - narrative_trajectory       + tenant_id
  - response_deployments       + tenant_id
  - approval_audit             + tenant_id
  - roi_snapshots              + tenant_id
  - campaign_tracker           + tenant_id
  - content_formats            + tenant_id

New tables:
  - tenants                    tenant account registry
  - tenant_api_keys            per-tenant API keys with role and expiry
"""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"
DEFAULT_TENANT_NAME = "Default"


def apply(cursor) -> None:
    # ── Create tenants table ───────────────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS tenants (
            tenant_id   TEXT PRIMARY KEY,
            name        TEXT NOT NULL UNIQUE,
            status      TEXT NOT NULL DEFAULT 'active',
            plan        TEXT NOT NULL DEFAULT 'starter',
            config_json TEXT,
            created_at  TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )

    # Insert default tenant if it doesn't exist
    cursor.execute(
        """
        INSERT OR IGNORE INTO tenants (tenant_id, name, status, plan)
        VALUES (?, ?, 'active', 'enterprise')
        """,
        (DEFAULT_TENANT_ID, DEFAULT_TENANT_NAME),
    )

    # ── Create tenant_api_keys table ───────────────────────────────────────────
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS tenant_api_keys (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id   TEXT NOT NULL REFERENCES tenants(tenant_id),
            key_hash    TEXT NOT NULL UNIQUE,
            key_prefix  TEXT NOT NULL,
            role        TEXT NOT NULL DEFAULT 'viewer',
            label       TEXT,
            expires_at  TEXT,
            revoked     INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL DEFAULT (datetime('now')),
            last_used_at TEXT
        )
        """
    )

    # ── Add tenant_id to core tables (SQLite-compatible: no IF NOT EXISTS for ADD COLUMN) ──

    _tables_to_extend = [
        "narrative_events",
        "generated_narratives",
        "generated_responses",
        "actor_identities",
        "narrative_trajectory",
        "response_deployments",
        "approval_audit",
        "roi_snapshots",
        "content_formats",
    ]

    for table in _tables_to_extend:
        try:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'")
        except Exception:
            # Column already exists — skip
            pass

    # campaign_tracker may have a different name — try both
    for table in ("campaign_tracker", "narrative_campaigns"):
        try:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'")
        except Exception:
            pass

    # ── Backfill existing rows ─────────────────────────────────────────────────
    # All existing rows get the default tenant — ensures no orphan data
    for table in _tables_to_extend:
        try:
            cursor.execute(
                f"UPDATE {table} SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
                (DEFAULT_TENANT_ID,),
            )
        except Exception:
            pass

    # ── Create indexes for tenant isolation queries ────────────────────────────
    index_specs = [
        ("idx_narrative_events_tenant", "narrative_events", "tenant_id"),
        ("idx_generated_narratives_tenant", "generated_narratives", "tenant_id"),
        ("idx_generated_responses_tenant", "generated_responses", "tenant_id"),
        ("idx_actor_identities_tenant", "actor_identities", "tenant_id"),
        ("idx_response_deployments_tenant", "response_deployments", "tenant_id"),
    ]

    for idx_name, table, column in index_specs:
        try:
            cursor.execute(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table} ({column})")
        except Exception:
            pass
