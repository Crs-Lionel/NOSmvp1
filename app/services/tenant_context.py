"""
Multi-Tenant Context for Narrative OS.

Provides thread-local tenant isolation across the entire application stack.
Every request is bound to a tenant_id extracted from the API key, which is
then used to filter all database queries automatically.

Usage in FastAPI (middleware wired in app/api/main.py):
    The TenantMiddleware class extracts the tenant_id from the authenticated
    API key header and binds it to the request context via contextvars.

Usage in service/repository code:
    from app.services.tenant_context import get_tenant_id, tenant_clause

    # Get current tenant (raises RuntimeError if not set)
    tid = get_tenant_id()

    # Build a SQL WHERE clause fragment for filtering
    clause, params = tenant_clause("t")    # → ("t.tenant_id = ?", ["...uuid..."])

    # Safe: returns default tenant rather than raising
    tid = get_tenant_id_safe()

Single-tenant mode:
    When MULTI_TENANT=false (default), all operations use DEFAULT_TENANT_ID
    and no isolation is enforced. This preserves backwards-compatibility with
    existing single-instance deployments.
"""

from __future__ import annotations

import os
from contextvars import ContextVar
from typing import Optional, Tuple

from app.services.logger import get_logger

logger = get_logger("tenant_context")

# ── Constants ──────────────────────────────────────────────────────────────────

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"

# ── Context variable ───────────────────────────────────────────────────────────

_tenant_id_var: ContextVar[Optional[str]] = ContextVar("tenant_id", default=None)


def _multi_tenant_enabled() -> bool:
    return os.environ.get("MULTI_TENANT", "false").strip().lower() == "true"


def is_multi_tenant_enabled() -> bool:
    """Public wrapper for runtime checks outside this module."""
    return _multi_tenant_enabled()


# ── Public API ─────────────────────────────────────────────────────────────────

def set_tenant_id(tenant_id: str) -> None:
    """Bind a tenant_id to the current async context / thread.

    Called once per request by TenantMiddleware after authenticating the
    API key. All downstream service calls within this request will see the
    same tenant_id.
    """
    _tenant_id_var.set(tenant_id)


def get_tenant_id() -> str:
    """Return the tenant_id bound to the current context.

    Returns:
        tenant_id string (UUID).

    Note:
        Returns DEFAULT_TENANT_ID when multi-tenancy is disabled OR when
        the context variable has not been set (e.g. background workers).
        Never raises; always returns a usable tenant_id.
    """
    if not _multi_tenant_enabled():
        return DEFAULT_TENANT_ID

    tid = _tenant_id_var.get(None)
    if tid is None:
        return DEFAULT_TENANT_ID
    return tid


def get_tenant_id_safe() -> str:
    """Alias for get_tenant_id() — always returns a valid tenant_id."""
    return get_tenant_id()


def require_tenant_id(*, source: str = "runtime") -> str:
    """Return the bound tenant_id or fail closed in multi-tenant mode.

    This is intended for sensitive paths where silently falling back to the
    default tenant would hide an isolation bug.
    """
    if not _multi_tenant_enabled():
        return DEFAULT_TENANT_ID

    tid = _tenant_id_var.get(None)
    if tid:
        return tid

    raise RuntimeError(
        f"Tenant context is required for {source} when MULTI_TENANT=true."
    )


def clear_tenant_id() -> None:
    """Clear the tenant_id from the current context (e.g. end of test)."""
    _tenant_id_var.set(None)


# ── SQL helpers ────────────────────────────────────────────────────────────────

def tenant_clause(
    table_alias: str = "",
    *,
    column: str = "tenant_id",
    placeholder: str = "?",
) -> Tuple[str, list]:
    """Return a (SQL fragment, params) tuple for tenant filtering.

    When multi-tenancy is disabled, returns an always-true fragment so
    existing queries are not changed structurally.

    Args:
        table_alias: Optional table alias prefix (e.g. "e" → "e.tenant_id = ?")
        column:      Column name (default: "tenant_id")
        placeholder: SQL placeholder ("?" for SQLite, "%s" for PostgreSQL)

    Returns:
        Tuple of (sql_fragment: str, params: list)

    Example:
        clause, params = tenant_clause("ne")
        query = f"SELECT * FROM narrative_events ne WHERE {clause}"
        cursor.execute(query, params)
    """
    if not _multi_tenant_enabled():
        return "1=1", []

    tid = get_tenant_id()
    col = f"{table_alias}.{column}" if table_alias else column
    return f"{col} = {placeholder}", [tid]


def tenant_filter_dict() -> dict:
    """Return a dict suitable for **kwargs-style ORM filtering.

    Example:
        filters = tenant_filter_dict()
        # → {"tenant_id": "00000000-..."}
    """
    return {"tenant_id": get_tenant_id()}


# ── Context manager ────────────────────────────────────────────────────────────

class TenantScope:
    """Context manager for setting a tenant_id scope in tests or scripts.

    Usage:
        with TenantScope("acme-tenant-id"):
            result = get_narratives()   # filtered to acme

        with TenantScope.default():
            result = get_all_narratives()   # uses default tenant
    """

    def __init__(self, tenant_id: str):
        self._tenant_id = tenant_id
        self._token = None

    def __enter__(self) -> "TenantScope":
        self._token = _tenant_id_var.set(self._tenant_id)
        return self

    def __exit__(self, *_) -> None:
        if self._token is not None:
            _tenant_id_var.reset(self._token)

    @classmethod
    def default(cls) -> "TenantScope":
        return cls(DEFAULT_TENANT_ID)


# ── FastAPI middleware ─────────────────────────────────────────────────────────

def make_tenant_middleware():
    """Return a Starlette middleware function that injects tenant_id per request.

    Extracts the tenant from the authenticated API key. The auth layer must
    have already resolved the key to a tenant_id and stored it as
    request.state.tenant_id.

    Wire into FastAPI app:
        from app.services.tenant_context import make_tenant_middleware
        app.middleware("http")(make_tenant_middleware())
    """
    from starlette.requests import Request  # type: ignore
    from starlette.responses import Response  # type: ignore

    async def tenant_middleware(request: Request, call_next) -> Response:
        # Try to get tenant_id set by auth middleware
        tenant_id = getattr(request.state, "tenant_id", None)

        if tenant_id and _multi_tenant_enabled():
            token = _tenant_id_var.set(tenant_id)
            try:
                response = await call_next(request)
            finally:
                _tenant_id_var.reset(token)
        else:
            # Single-tenant or unauthenticated — use default
            token = _tenant_id_var.set(DEFAULT_TENANT_ID)
            try:
                response = await call_next(request)
            finally:
                _tenant_id_var.reset(token)

        return response

    return tenant_middleware


# ── Repository helpers ─────────────────────────────────────────────────────────

def apply_tenant_filter(
    sql: str,
    params: list,
    *,
    table_alias: str = "",
    placeholder: str = "?",
) -> Tuple[str, list]:
    """Append a tenant_id filter to an existing SQL WHERE clause.

    Handles both queries that already have WHERE and those that don't.

    Args:
        sql:          SQL string (may or may not end with WHERE clause)
        params:       Existing params list (will be appended to)
        table_alias:  Optional table alias for the tenant_id column
        placeholder:  SQL placeholder string

    Returns:
        (modified_sql, modified_params)

    Example:
        sql, params = apply_tenant_filter(
            "SELECT * FROM narrative_events WHERE risk_level = ?",
            ["CRITICAL"],
        )
        # → "SELECT * FROM narrative_events WHERE risk_level = ? AND tenant_id = ?",
        #   ["CRITICAL", "00000000-..."]
    """
    clause, clause_params = tenant_clause(table_alias, placeholder=placeholder)
    if clause == "1=1":
        return sql, params

    # Detect if there's already a WHERE clause
    sql_upper = sql.upper().strip()
    if "WHERE" in sql_upper:
        modified = sql.rstrip() + f" AND {clause}"
    else:
        modified = sql.rstrip() + f" WHERE {clause}"

    return modified, list(params) + clause_params


# ── Lookup helper (called from auth layer) ────────────────────────────────────

def resolve_tenant_from_key_hash(key_hash: str) -> Optional[str]:
    """Look up tenant_id for a hashed API key.

    Called by the auth middleware after hashing the incoming X-API-Key header.
    Returns None if the key is not found or is revoked/expired.
    """
    try:
        from app.storage.db_provider import connect, return_connection
        from datetime import datetime, timezone
        conn = connect()
        try:
            row = conn.execute(
                """
                SELECT tenant_id, expires_at, revoked
                FROM tenant_api_keys
                WHERE key_hash = ?
                LIMIT 1
                """,
                (key_hash,),
            ).fetchone()
        finally:
            return_connection(conn)

        if row is None:
            return None

        row = dict(row)
        if row.get("revoked"):
            return None

        expires_at = row.get("expires_at")
        if expires_at:
            try:
                exp = datetime.fromisoformat(str(expires_at))
                if exp.tzinfo is None:
                    from datetime import timezone
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp < datetime.now(timezone.utc):
                    return None
            except Exception:
                pass

        return str(row["tenant_id"])

    except Exception as exc:
        logger.debug("Tenant key resolution failed: %s", exc)
        return None
