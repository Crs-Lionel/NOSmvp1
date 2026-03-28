"""Migration 0046 — policy versions (Phase 5B Policy Runtime).

policy_versions: immutable, append-only audit log of all policy bundles
                 pushed to this node. Semantic versioning (vX.Y.Z).
                 Rows are NEVER updated or deleted — full audit history
                 is preserved for compliance and rollback.

policy_assignments: tracks which policy version is currently active
                    per policy_type + environment combination.
"""


def apply(cursor) -> None:
    # ── Policy version registry (append-only audit log) ───────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS policy_versions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            policy_id       TEXT NOT NULL UNIQUE,
            policy_type     TEXT NOT NULL,
            semver          TEXT NOT NULL,
            semver_major    INTEGER NOT NULL DEFAULT 0,
            semver_minor    INTEGER NOT NULL DEFAULT 0,
            semver_patch    INTEGER NOT NULL DEFAULT 0,
            bundle_hash     TEXT NOT NULL,
            bundle_size     INTEGER,
            content_json    TEXT,
            pushed_by       TEXT NOT NULL DEFAULT 'control_plane',
            environment     TEXT NOT NULL DEFAULT 'all',
            description     TEXT,
            tenant_id       TEXT NOT NULL DEFAULT 'default',
            created_at      TEXT NOT NULL
        )
    """)
    _idx(cursor, "idx_pv_type_semver",   "policy_versions", "policy_type, semver_major DESC, semver_minor DESC, semver_patch DESC")
    _idx(cursor, "idx_pv_hash",          "policy_versions", "bundle_hash")
    _idx(cursor, "idx_pv_tenant_type",   "policy_versions", "tenant_id, policy_type, created_at DESC")
    _idx(cursor, "idx_pv_environment",   "policy_versions", "environment, policy_type")

    # ── Active policy assignment ───────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS policy_assignments (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            policy_type     TEXT NOT NULL,
            environment     TEXT NOT NULL DEFAULT 'all',
            active_policy_id TEXT NOT NULL,
            assigned_by     TEXT NOT NULL DEFAULT 'control_plane',
            assigned_at     TEXT NOT NULL,
            tenant_id       TEXT NOT NULL DEFAULT 'default',
            UNIQUE(policy_type, environment, tenant_id)
        )
    """)
    _idx(cursor, "idx_pa_type_env", "policy_assignments", "policy_type, environment, tenant_id")

    # ── Policy evaluation audit log (append-only) ─────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS policy_audit_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            policy_id       TEXT NOT NULL,
            policy_type     TEXT NOT NULL,
            decision        TEXT NOT NULL,
            input_hash      TEXT,
            actor_id        TEXT,
            actor_role      TEXT,
            resource        TEXT,
            action          TEXT,
            reason          TEXT,
            tenant_id       TEXT NOT NULL DEFAULT 'default',
            evaluated_at    TEXT NOT NULL
        )
    """)
    _idx(cursor, "idx_pal_policy_id",   "policy_audit_log", "policy_id, evaluated_at DESC")
    _idx(cursor, "idx_pal_actor",       "policy_audit_log", "actor_id, evaluated_at DESC")
    _idx(cursor, "idx_pal_tenant_time", "policy_audit_log", "tenant_id, evaluated_at DESC")
    _idx(cursor, "idx_pal_decision",    "policy_audit_log", "decision, policy_type, evaluated_at DESC")


def _idx(cursor, name: str, table: str, cols: str) -> None:
    try:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
    except Exception:
        pass
