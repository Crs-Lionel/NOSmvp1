"""Tests for secrets_provider — env/AWS/Vault backends."""


def test_env_provider_returns_empty_dict():
    from app.services.secrets_provider import load_secrets

    result = load_secrets({"SECRETS_PROVIDER": "env"})
    assert result == {}


def test_default_provider_is_env():
    from app.services.secrets_provider import load_secrets

    result = load_secrets({})
    assert result == {}


def test_unknown_provider_falls_back_to_env():
    from app.services.secrets_provider import load_secrets

    result = load_secrets({"SECRETS_PROVIDER": "nonexistent_backend"})
    assert result == {}


def test_aws_provider_without_boto3_returns_empty(monkeypatch):
    """If boto3 is not installed, should log a warning and return {}."""
    import sys
    import importlib

    # Temporarily hide boto3 if present
    boto3_backup = sys.modules.pop("boto3", None)
    botocore_backup = sys.modules.pop("botocore", None)
    sys.modules["boto3"] = None  # type: ignore[assignment]

    try:
        import app.services.secrets_provider as sp_module
        importlib.reload(sp_module)
        result = sp_module.load_secrets(
            {"SECRETS_PROVIDER": "aws_secrets_manager", "AWS_SECRET_NAME": "my-secret"}
        )
        assert result == {}
    finally:
        del sys.modules["boto3"]
        if boto3_backup is not None:
            sys.modules["boto3"] = boto3_backup
        if botocore_backup is not None:
            sys.modules["botocore"] = botocore_backup


def test_aws_provider_missing_secret_name_returns_empty():
    from app.services.secrets_provider import load_secrets

    result = load_secrets({"SECRETS_PROVIDER": "aws_secrets_manager", "AWS_SECRET_NAME": ""})
    assert result == {}


def test_vault_provider_missing_config_returns_empty():
    from app.services.secrets_provider import load_secrets

    result = load_secrets(
        {"SECRETS_PROVIDER": "vault", "VAULT_ADDR": "", "VAULT_TOKEN": "", "VAULT_SECRET_PATH": ""}
    )
    assert result == {}


def test_vault_provider_without_hvac_returns_empty(monkeypatch):
    import sys
    import importlib

    hvac_backup = sys.modules.pop("hvac", None)
    sys.modules["hvac"] = None  # type: ignore[assignment]

    try:
        import app.services.secrets_provider as sp_module
        importlib.reload(sp_module)
        result = sp_module.load_secrets(
            {
                "SECRETS_PROVIDER": "vault",
                "VAULT_ADDR": "http://127.0.0.1:8200",
                "VAULT_TOKEN": "root",
                "VAULT_SECRET_PATH": "secret/narrative-os",
            }
        )
        assert result == {}
    finally:
        del sys.modules["hvac"]
        if hvac_backup is not None:
            sys.modules["hvac"] = hvac_backup
