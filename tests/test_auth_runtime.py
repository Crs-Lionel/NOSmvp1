import importlib
import pytest


class _FakeStreamlit:
    def __init__(self):
        self.session_state = {}


def test_prod_requires_dashboard_password(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("OPENROUTER_API_KEY", "live-key")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "local_only")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected missing dashboard password to fail in prod"
    except RuntimeError as exc:
        assert "DASHBOARD_PASSWORD" in str(exc)


def test_postgres_requires_database_url(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENROUTER_API_KEY", "live-key")
    monkeypatch.setenv("DATABASE_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected postgres without URL to fail"
    except RuntimeError as exc:
        assert "DATABASE_URL" in str(exc)


def test_dev_requires_dashboard_username(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENROUTER_API_KEY", "live-key")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("QUEUE_BACKEND", "sqlite")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")
    monkeypatch.setenv("DASHBOARD_USERNAME", "")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected missing dashboard username to fail in dev"
    except RuntimeError as exc:
        assert "DASHBOARD_USERNAME" in str(exc)


def test_bind_dashboard_tenant_requires_explicit_scope_in_multi_tenant(monkeypatch):
    monkeypatch.setenv("MULTI_TENANT", "true")
    monkeypatch.delenv("DASHBOARD_TENANT_ID", raising=False)

    from app.services import auth as auth_module

    auth_module = importlib.reload(auth_module)

    with pytest.raises(RuntimeError) as exc:
        auth_module.bind_dashboard_tenant(_FakeStreamlit())

    assert "DASHBOARD_TENANT_ID" in str(exc.value)


def test_bind_dashboard_tenant_sets_session_scope(monkeypatch):
    monkeypatch.setenv("MULTI_TENANT", "true")
    monkeypatch.setenv("DASHBOARD_TENANT_ID", "tenant-acme")

    from app.services import auth as auth_module
    from app.services import tenant_context as tenant_module

    tenant_module = importlib.reload(tenant_module)
    auth_module = importlib.reload(auth_module)

    streamlit_module = _FakeStreamlit()
    tenant_id = auth_module.bind_dashboard_tenant(streamlit_module)

    assert tenant_id == "tenant-acme"
    assert streamlit_module.session_state["dashboard_tenant_id"] == "tenant-acme"
    assert tenant_module.get_tenant_id() == "tenant-acme"
