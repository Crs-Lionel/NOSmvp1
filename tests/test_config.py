import importlib
import re
from pathlib import Path
from uuid import uuid4


def _make_workspace_dir(name: str) -> Path:
    path = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_validate_runtime_config_requires_openrouter(monkeypatch):
    base_dir = _make_workspace_dir("config_missing_key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected runtime validation to fail without OPENROUTER_API_KEY"
    except RuntimeError as exc:
        assert "OPENROUTER_API_KEY" in str(exc)


def test_validate_runtime_config_creates_log_dir(monkeypatch):
    base_dir = _make_workspace_dir("config_log_dir")
    log_dir = base_dir / "logs"
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(log_dir))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    settings = settings_module.validate_runtime_config(require_openrouter=True)

    assert settings.log_dir.exists()


def test_validate_runtime_config_rejects_placeholder_openrouter_key(monkeypatch):
    base_dir = _make_workspace_dir("config_placeholder_key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected placeholder key to fail validation"
    except RuntimeError as exc:
        assert "OPENROUTER_API_KEY" in str(exc)


def test_validate_runtime_config_rejects_unknown_app_env(monkeypatch):
    base_dir = _make_workspace_dir("config_bad_env")
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected invalid APP_ENV to fail validation"
    except RuntimeError as exc:
        assert "APP_ENV" in str(exc)


def test_validate_runtime_config_rejects_hash_fallback_in_prod(monkeypatch):
    base_dir = _make_workspace_dir("config_prod_hash")
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "hash")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    try:
        settings_module.validate_runtime_config(require_openrouter=True)
        assert False, "Expected prod hash fallback to fail validation"
    except RuntimeError as exc:
        assert "EMBEDDING_FALLBACK_MODE" in str(exc)


def test_validate_runtime_config_warns_prod_single_tenant(monkeypatch, caplog):
    """prod + MULTI_TENANT=false should log a WARNING, not raise."""
    import logging
    base_dir = _make_workspace_dir("config_prod_single_tenant")
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("MULTI_TENANT", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "local_only")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "strongpassword")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    with caplog.at_level(logging.WARNING, logger="narrative_os.settings"):
        settings_module.validate_runtime_config(require_openrouter=False)

    assert any("MULTI_TENANT" in msg for msg in caplog.messages), (
        "Expected MULTI_TENANT warning in prod single-tenant mode"
    )


def test_validate_runtime_config_does_not_warn_when_multi_tenant_enabled_in_prod(monkeypatch, caplog):
    import logging

    base_dir = _make_workspace_dir("config_prod_multi_tenant")
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("MULTI_TENANT", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "local_only")
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "strongpassword")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    with caplog.at_level(logging.WARNING, logger="narrative_os.settings"):
        settings_module.validate_runtime_config(require_openrouter=False)

    assert not any("MULTI_TENANT" in msg for msg in caplog.messages)


def test_validate_runtime_config_does_not_warn_on_single_tenant_in_local(monkeypatch, caplog):
    import logging

    base_dir = _make_workspace_dir("config_local_single_tenant")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("MULTI_TENANT", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    with caplog.at_level(logging.WARNING, logger="narrative_os.settings"):
        settings_module.validate_runtime_config(require_openrouter=False)

    assert not any("MULTI_TENANT" in msg for msg in caplog.messages)


def test_validate_runtime_config_allows_cli_without_dashboard_credentials(monkeypatch):
    base_dir = _make_workspace_dir("config_cli_without_dashboard")
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DASHBOARD_PASSWORD", "")
    monkeypatch.setenv("DASHBOARD_USERNAME", "")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    settings = settings_module.validate_runtime_config(
        require_openrouter=False,
        require_dashboard_credentials=False,
    )

    assert settings.app_env == "dev"


def test_validate_runtime_config_warns_on_default_narrative_context(monkeypatch, caplog):
    import logging

    base_dir = _make_workspace_dir("config_default_context")
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "strongpassword")
    monkeypatch.delenv("NARRATIVE_CONTEXT", raising=False)

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    with caplog.at_level(logging.WARNING, logger="narrative_os.settings"):
        settings_module.validate_runtime_config(require_openrouter=False)

    assert any("NARRATIVE_CONTEXT" in msg for msg in caplog.messages)


def test_validate_runtime_config_warns_on_wildcard_cors_in_prod(monkeypatch, caplog):
    import logging

    base_dir = _make_workspace_dir("config_wildcard_cors")
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("OPENROUTER_API_KEY", "real-openrouter-key")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "strongpassword")
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "local_only")
    monkeypatch.setenv("CORS_ORIGINS", "*")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    settings_module = importlib.reload(settings_module)

    with caplog.at_level(logging.WARNING, logger="narrative_os.settings"):
        settings_module.validate_runtime_config(require_openrouter=False)

    assert any("CORS_ORIGINS" in msg for msg in caplog.messages)


def test_env_example_covers_all_settings_vars():
    repo_root = Path(__file__).parent.parent
    settings_src = (repo_root / "app/config/settings.py").read_text(encoding="utf-8")
    example_src = (repo_root / ".env.example").read_text(encoding="utf-8")

    declared = set(
        re.findall(r'env\.get\(\s*["\']([A-Z_][A-Z0-9_]*)["\']', settings_src)
    )
    missing = [var for var in sorted(declared) if var not in example_src]

    assert not missing, (
        f"{len(missing)} variable(s) in settings.py missing from .env.example:\n"
        + "\n".join(f"  {var}" for var in missing)
    )


def test_env_example_covers_channel_adapter_vars():
    repo_root = Path(__file__).parent.parent
    channel_dir = repo_root / "app/deployment/channels"
    example_src = (repo_root / ".env.example").read_text(encoding="utf-8")

    declared = set()
    for py_file in channel_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        declared |= set(
            re.findall(r'os\.environ\.get\(\s*["\']([A-Z_][A-Z0-9_]*)["\']', src)
        )

    missing = [var for var in sorted(declared) if var not in example_src]
    assert not missing, (
        f"{len(missing)} channel adapter var(s) missing from .env.example:\n"
        + "\n".join(f"  {var}" for var in missing)
    )
