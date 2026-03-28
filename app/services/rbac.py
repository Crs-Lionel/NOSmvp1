"""RBAC / ABAC service.

Provides per-resource, per-action permission enforcement for every API endpoint.

Role hierarchy (cumulative — each role inherits all lower permissions):
    viewer → analyst → operator → admin → super_admin

Resources:
    narratives, nti_scores, actor_graph, deployments, approvals,
    audit_logs, calibration, lineage, briefs, responses, workers, metrics

Actions:
    read, write, approve, deploy, export, calibrate, admin

Usage
-----
In FastAPI endpoint:

    from app.services.rbac import require_permission, get_request_role

    @app.get("/api/v1/narratives")
    def list_narratives(role: str = Depends(get_request_role)):
        require_permission(role, "narratives", "read")
        ...

Or as a dependency directly:

    @app.post("/api/v1/deploy")
    def deploy(
        _: None = Depends(permission_dep("deployments", "deploy")),
    ): ...
"""
from __future__ import annotations

import hashlib
import threading
from typing import Any

from fastapi import Depends, Header, HTTPException, status

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id

logger = get_logger("rbac")

# ── In-memory permission cache ─────────────────────────────────────────────────
_perm_cache: dict[str, set[tuple[str, str]]] | None = None
_cache_lock = threading.Lock()


def _load_permissions() -> dict[str, set[tuple[str, str]]]:
    """Load all role→(resource,action) grants from DB into memory."""
    global _perm_cache
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()
        rows = execute(conn, "SELECT role, resource, action FROM rbac_permissions").fetchall()
        cache: dict[str, set[tuple[str, str]]] = {}
        for row in rows:
            role = row[0] if isinstance(row, (list, tuple)) else row["role"]
            resource = row[1] if isinstance(row, (list, tuple)) else row["resource"]
            action = row[2] if isinstance(row, (list, tuple)) else row["action"]
            cache.setdefault(role, set()).add((resource, action))
        return cache
    except Exception as exc:
        logger.warning("Failed to load RBAC permissions from DB: %s", exc)
        return {}


def _get_permissions() -> dict[str, set[tuple[str, str]]]:
    global _perm_cache
    if _perm_cache is not None:
        return _perm_cache
    with _cache_lock:
        if _perm_cache is None:
            _perm_cache = _load_permissions()
        return _perm_cache


def invalidate_permission_cache() -> None:
    """Force reload on next access (call after role/permission changes)."""
    global _perm_cache
    with _cache_lock:
        _perm_cache = None


# ── Core permission check ──────────────────────────────────────────────────────

def has_permission(role: str, resource: str, action: str) -> bool:
    """Return True if role is allowed to perform action on resource.

    super_admin bypasses all checks.
    Wildcard permissions ("*", "*") are respected.
    """
    if role == "super_admin":
        return True

    perms = _get_permissions()
    role_perms = perms.get(role, set())

    # Exact match
    if (resource, action) in role_perms:
        return True

    # Wildcard resource or action
    if ("*", "*") in role_perms:
        return True
    if (resource, "*") in role_perms:
        return True
    if ("*", action) in role_perms:
        return True

    return False


def require_permission(role: str, resource: str, action: str) -> None:
    """Raise HTTP 403 if role cannot perform action on resource."""
    if not has_permission(role, resource, action):
        logger.warning(
            "RBAC denied: role=%s resource=%s action=%s tenant=%s",
            role, resource, action, get_tenant_id(),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{role}' is not permitted to {action} on {resource}",
        )


# ── API key → role resolution ──────────────────────────────────────────────────

def _hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


_LEGACY_ROLE_MAP = {
    "viewer": "viewer",
    "admin":  "admin",
}


def resolve_role_from_key(api_key: str) -> str:
    """Resolve the RBAC role for an API key.

    Lookup order:
    1. rbac_permissions table (api_key_roles)
    2. Legacy api_key_role() from auth.py (admin/viewer)
    3. Default: viewer
    """
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()
        row = execute(
            conn,
            "SELECT role FROM api_key_roles WHERE key_hash = ?",
            (_hash_key(api_key),),
        ).fetchone()
        if row:
            return row[0] if isinstance(row, (list, tuple)) else row["role"]
    except Exception:
        pass

    # Fall back to legacy flat role
    try:
        from app.services.auth import api_key_role
        legacy = api_key_role(api_key)
        return _LEGACY_ROLE_MAP.get(legacy, "viewer")
    except Exception:
        pass

    return "viewer"


# ── FastAPI dependencies ───────────────────────────────────────────────────────

def get_request_role(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> str:
    """FastAPI dependency — extract role from X-API-Key header."""
    if not x_api_key:
        return "viewer"
    return resolve_role_from_key(x_api_key)


def permission_dep(resource: str, action: str):
    """FastAPI dependency factory — enforces a specific permission.

    Usage:
        @app.post("/deploy")
        def deploy(_: None = Depends(permission_dep("deployments", "deploy"))):
            ...
    """
    def _check(role: str = Depends(get_request_role)) -> None:
        require_permission(role, resource, action)

    return _check


# ── Role management helpers ────────────────────────────────────────────────────

def assign_key_role(api_key: str, role: str, tenant_id: str | None = None, description: str = "") -> None:
    """Assign an RBAC role to an API key (upsert)."""
    from datetime import datetime, timezone
    from app.storage.database import get_connection
    from app.storage.sql_backend import execute
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO api_key_roles (key_hash, role, tenant_id, description, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(key_hash) DO UPDATE SET role=excluded.role, tenant_id=excluded.tenant_id
        """,
        (
            _hash_key(api_key),
            role,
            tenant_id or get_tenant_id(),
            description,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    invalidate_permission_cache()


def list_roles() -> list[dict[str, Any]]:
    """Return all defined roles with their permission counts."""
    from app.storage.database import get_connection
    from app.storage.sql_backend import execute
    conn = get_connection()
    rows = execute(conn, "SELECT name, description FROM rbac_roles ORDER BY name").fetchall()
    perms = _get_permissions()
    result = []
    for row in rows:
        name = row[0] if isinstance(row, (list, tuple)) else row["name"]
        desc = row[1] if isinstance(row, (list, tuple)) else row["description"]
        result.append({
            "role": name,
            "description": desc,
            "permission_count": len(perms.get(name, set())),
        })
    return result
