import hmac
import os
import threading
from datetime import datetime, timedelta, timezone

from app.config.settings import get_settings
from app.storage.audit_repository import record_audit_event
from app.services.tenant_context import DEFAULT_TENANT_ID, clear_tenant_id, is_multi_tenant_enabled, set_tenant_id

LOCAL_HOSTS = {"127.0.0.1", "localhost"}
_FAILED_AUTH_ATTEMPTS: dict[str, dict[str, float | int]] = {}
_FAILED_AUTH_LOCK = threading.Lock()


def _is_dashboard_externally_exposed(settings) -> bool:
    return settings.dashboard_host.lower() not in LOCAL_HOSTS


def is_dashboard_auth_required() -> bool:
    settings = get_settings()
    return settings.app_env != "local" or _is_dashboard_externally_exposed(settings)


def require_dashboard_access(streamlit_module):
    settings = get_settings()

    if not is_dashboard_auth_required():
        return

    username = settings.dashboard_username
    password = settings.dashboard_password
    if not username or not password:
        streamlit_module.error("Dashboard credentials are not configured.")
        streamlit_module.stop()

    expires_at = streamlit_module.session_state.get("dashboard_auth_expires_at")
    if streamlit_module.session_state.get("dashboard_authenticated") and expires_at:
        try:
            expiry = datetime.fromisoformat(expires_at)
        except ValueError:
            expiry = None

        if expiry and expiry > datetime.now(timezone.utc):
            return

    entered_username = streamlit_module.text_input("Dashboard Username")
    entered_password = streamlit_module.text_input("Dashboard Password", type="password")
    if streamlit_module.button("Unlock Dashboard"):
        identifier = f"dashboard:{entered_username or 'unknown'}"
        retry_after = get_auth_retry_after(identifier)
        if retry_after is not None:
            streamlit_module.error(f"Too many failed attempts. Retry in {retry_after} seconds.")
            streamlit_module.stop()
        if credentials_match(entered_username, entered_password, username, password):
            clear_auth_failures(identifier)
            streamlit_module.session_state["dashboard_authenticated"] = True
            streamlit_module.session_state["dashboard_auth_expires_at"] = (
                datetime.now(timezone.utc)
                + timedelta(minutes=settings.dashboard_session_ttl_minutes)
            ).isoformat()
            streamlit_module.rerun()
        else:
            record_auth_failure(identifier)
            streamlit_module.error("Invalid password.")
            streamlit_module.stop()

    streamlit_module.info("Authentication required.")
    streamlit_module.stop()


def bind_dashboard_tenant(streamlit_module) -> str:
    """Bind an explicit tenant scope for Streamlit sessions.

    The dashboard reads from repositories and some direct SQL paths, so in
    multi-tenant mode we fail closed unless an explicit tenant scope is
    configured for the running dashboard instance.
    """
    if not is_multi_tenant_enabled():
        set_tenant_id(DEFAULT_TENANT_ID)
        streamlit_module.session_state["dashboard_tenant_id"] = DEFAULT_TENANT_ID
        return DEFAULT_TENANT_ID

    tenant_id = (os.environ.get("DASHBOARD_TENANT_ID") or "").strip()
    if not tenant_id:
        clear_tenant_id()
        raise RuntimeError(
            "DASHBOARD_TENANT_ID must be set when MULTI_TENANT=true to prevent cross-tenant dashboard access."
        )

    set_tenant_id(tenant_id)
    streamlit_module.session_state["dashboard_tenant_id"] = tenant_id
    return tenant_id


def require_local_runtime_for_sensitive_mode():
    settings = get_settings()
    host = settings.dashboard_host.lower()
    app_env = settings.app_env

    if app_env == "local" and host not in LOCAL_HOSTS:
        raise RuntimeError(
            "Local mode must use DASHBOARD_HOST=localhost or 127.0.0.1."
        )


def get_masked_runtime_profile():
    settings = get_settings()
    return {
        "app_env": settings.app_env,
        "database_backend": settings.database_backend,
        "queue_backend": settings.queue_backend,
        "dashboard_host": settings.dashboard_host,
        "dashboard_username": settings.dashboard_username,
        "dashboard_password_configured": bool(settings.dashboard_password),
        "dashboard_auth_required": is_dashboard_auth_required(),
        "dashboard_session_ttl_minutes": settings.dashboard_session_ttl_minutes,
        "dashboard_externally_exposed": _is_dashboard_externally_exposed(settings),
        "api_viewer_key_configured": bool(settings.api_viewer_key),
        "api_admin_key_configured": bool(settings.api_admin_key),
    }


def credentials_match(
    entered_username: str,
    entered_password: str,
    expected_username: str,
    expected_password: str,
) -> bool:
    return hmac.compare_digest(entered_username or "", expected_username or "") and hmac.compare_digest(
        entered_password or "",
        expected_password or "",
    )


def api_key_role(api_key: str | None) -> str | None:
    settings = get_settings()
    if api_key and settings.api_admin_key and hmac.compare_digest(api_key, settings.api_admin_key):
        return "admin"
    if api_key and settings.api_viewer_key and hmac.compare_digest(api_key, settings.api_viewer_key):
        return "viewer"
    return None


def get_auth_retry_after(identifier: str) -> int | None:
    settings = get_settings()
    now = datetime.now(timezone.utc).timestamp()
    with _FAILED_AUTH_LOCK:
        bucket = _FAILED_AUTH_ATTEMPTS.get(identifier)
        if not bucket:
            return None
        window_start = float(bucket.get("window_start", now))
        if now - window_start > settings.auth_rate_limit_window_seconds:
            _FAILED_AUTH_ATTEMPTS.pop(identifier, None)
            return None
        if int(bucket.get("count", 0)) < settings.auth_rate_limit_failures:
            return None
        elapsed = now - window_start
        remaining = max(int(settings.auth_rate_limit_retry_after_seconds - elapsed), 1)
        return remaining


def record_auth_failure(identifier: str) -> None:
    settings = get_settings()
    now = datetime.now(timezone.utc).timestamp()
    with _FAILED_AUTH_LOCK:
        bucket = _FAILED_AUTH_ATTEMPTS.get(identifier)
        if not bucket or now - float(bucket.get("window_start", now)) > settings.auth_rate_limit_window_seconds:
            _FAILED_AUTH_ATTEMPTS[identifier] = {"count": 1, "window_start": now, "last_attempt": now}
            return
        bucket["count"] = int(bucket.get("count", 0)) + 1
        bucket["last_attempt"] = now


def clear_auth_failures(identifier: str) -> None:
    with _FAILED_AUTH_LOCK:
        _FAILED_AUTH_ATTEMPTS.pop(identifier, None)


def audit_auth_attempt(
    *,
    actor_type: str,
    actor_id: str,
    role: str,
    status: str,
    resource: str,
    detail: str | None = None,
):
    try:
        record_audit_event(
            actor_type=actor_type,
            actor_id=actor_id,
            role=role,
            action="authenticate",
            status=status,
            resource=resource,
            detail=detail,
        )
    except Exception:
        # Audit logging should never block the user-facing auth path.
        return
