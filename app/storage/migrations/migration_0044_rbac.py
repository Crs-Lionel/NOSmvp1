"""Migration 0044 — RBAC / ABAC tables.

Creates:
  roles          — named roles (viewer, analyst, operator, admin, super_admin)
  permissions    — (role, resource, action) triples
  api_key_roles  — maps API key hash to role + tenant

Default permissions are seeded as part of this migration.
"""

ROLES = ["viewer", "analyst", "operator", "admin", "super_admin"]

# (resource, action) pairs granted per role — cumulative (each role inherits lower roles)
_ROLE_GRANTS: dict[str, list[tuple[str, str]]] = {
    "viewer": [
        ("narratives",     "read"),
        ("nti_scores",     "read"),
        ("actor_graph",    "read"),
        ("deployments",    "read"),
    ],
    "analyst": [
        ("calibration",    "read"),
        ("calibration",    "write"),
        ("audit_logs",     "export"),
        ("lineage",        "read"),
        ("briefs",         "read"),
        ("briefs",         "export"),
    ],
    "operator": [
        ("approvals",      "read"),
        ("approvals",      "approve"),
        ("deployments",    "deploy"),
        ("responses",      "write"),
    ],
    "admin": [
        ("narratives",     "write"),
        ("actor_graph",    "write"),
        ("audit_logs",     "read"),
        ("workers",        "read"),
        ("workers",        "write"),
        ("metrics",        "read"),
    ],
    "super_admin": [
        ("*",              "*"),
    ],
}

# Build cumulative grants — each role includes all grants from lower roles
_ROLE_ORDER = ["viewer", "analyst", "operator", "admin", "super_admin"]


def _cumulative_grants() -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    accumulated: list[tuple[str, str]] = []
    for role in _ROLE_ORDER:
        accumulated = accumulated + _ROLE_GRANTS.get(role, [])
        for resource, action in accumulated:
            rows.append((role, resource, action))
    return rows


def apply(cursor) -> None:
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rbac_roles (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL UNIQUE,
            description TEXT,
            created_at  TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rbac_permissions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            role        TEXT NOT NULL,
            resource    TEXT NOT NULL,
            action      TEXT NOT NULL,
            UNIQUE(role, resource, action)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_key_roles (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            key_hash    TEXT NOT NULL UNIQUE,
            role        TEXT NOT NULL DEFAULT 'viewer',
            tenant_id   TEXT NOT NULL DEFAULT 'default',
            description TEXT,
            created_at  TEXT NOT NULL,
            expires_at  TEXT
        )
    """)

    try:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_key_roles_hash ON api_key_roles (key_hash)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_rbac_perms_role ON rbac_permissions (role, resource, action)")
    except Exception:
        pass

    # Seed roles
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    descriptions = {
        "viewer":      "Read-only access to narratives, scores, and actor graph",
        "analyst":     "Viewer + calibration writes + audit/brief export",
        "operator":    "Analyst + approval and deployment rights",
        "admin":       "Operator + full write access + audit read",
        "super_admin": "Unrestricted access across all resources and tenants",
    }
    for role in ROLES:
        try:
            cursor.execute(
                "INSERT OR IGNORE INTO rbac_roles (name, description, created_at) VALUES (?, ?, ?)",
                (role, descriptions[role], now),
            )
        except Exception:
            pass

    # Seed permissions
    for role, resource, action in _cumulative_grants():
        try:
            cursor.execute(
                "INSERT OR IGNORE INTO rbac_permissions (role, resource, action) VALUES (?, ?, ?)",
                (role, resource, action),
            )
        except Exception:
            pass
