"""Secrets provider — overlay secrets from AWS Secrets Manager, HashiCorp Vault, or env (default).

Usage
-----
Call `load_secrets()` once during settings initialisation. It returns a dict of key→value
pairs that are merged on top of the raw env dict, so any secret configured in the external
store takes precedence over what is in .env files.

Supported backends (set via SECRETS_PROVIDER env var):
  env              — no-op, secrets come from environment variables (default)
  aws_secrets_manager — pulls a single JSON secret by AWS_SECRET_NAME
  vault            — pulls a KV-v2 secret from VAULT_SECRET_PATH using VAULT_ADDR + VAULT_TOKEN

Both external backends fail gracefully: if the SDK is not installed or the call fails,
a warning is logged and an empty dict is returned so the application still starts.
"""
import json
import os

from app.services.logger import get_logger

logger = get_logger("secrets_provider")

_SUPPORTED_PROVIDERS = {"env", "aws_secrets_manager", "vault"}


def load_secrets(env: dict[str, str] | None = None) -> dict[str, str]:
    """Return a dict of secrets to overlay on the environment.

    Args:
        env: Optional pre-loaded env dict. If None, os.environ is used to
             detect the provider and configuration keys.

    Returns:
        A flat dict of {SECRET_KEY: secret_value} strings to merge into the
        application settings.  Returns {} on any error so startup is never
        blocked.
    """
    source = (env or os.environ).get("SECRETS_PROVIDER", "env").strip().lower()

    if source not in _SUPPORTED_PROVIDERS:
        logger.warning("Unknown SECRETS_PROVIDER=%r — falling back to env", source)
        source = "env"

    if source == "env":
        return {}

    if source == "aws_secrets_manager":
        return _load_aws_secrets(env or os.environ)

    if source == "vault":
        return _load_vault_secrets(env or os.environ)

    return {}


def _load_aws_secrets(env: dict[str, str]) -> dict[str, str]:
    secret_name = env.get("AWS_SECRET_NAME", "").strip()
    region = env.get("AWS_REGION", "us-east-1").strip()

    if not secret_name:
        logger.warning("SECRETS_PROVIDER=aws_secrets_manager but AWS_SECRET_NAME is not set — skipping")
        return {}

    try:
        import boto3  # type: ignore[import]
        from botocore.exceptions import ClientError  # type: ignore[import]
    except ImportError:
        logger.warning("boto3 is not installed — cannot use aws_secrets_manager provider. Run: pip install boto3")
        return {}

    try:
        client = boto3.client("secretsmanager", region_name=region)
        response = client.get_secret_value(SecretId=secret_name)
        raw = response.get("SecretString") or ""
        secrets = json.loads(raw)
        if not isinstance(secrets, dict):
            logger.warning("AWS secret %r is not a JSON object — skipping", secret_name)
            return {}
        logger.info("Loaded %d secrets from AWS Secrets Manager secret=%r", len(secrets), secret_name)
        return {str(k): str(v) for k, v in secrets.items()}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load AWS secret %r: %s", secret_name, exc)
        return {}


def _load_vault_secrets(env: dict[str, str]) -> dict[str, str]:
    vault_addr = env.get("VAULT_ADDR", "").strip()
    vault_token = env.get("VAULT_TOKEN", "").strip()
    secret_path = env.get("VAULT_SECRET_PATH", "").strip()

    if not vault_addr or not vault_token or not secret_path:
        logger.warning(
            "SECRETS_PROVIDER=vault but VAULT_ADDR, VAULT_TOKEN, or VAULT_SECRET_PATH is not set — skipping"
        )
        return {}

    try:
        import hvac  # type: ignore[import]
    except ImportError:
        logger.warning("hvac is not installed — cannot use vault provider. Run: pip install hvac")
        return {}

    try:
        client = hvac.Client(url=vault_addr, token=vault_token)
        # Assumes KV v2 — path format: "secret/data/<path>"
        mount_point, *path_parts = secret_path.lstrip("/").split("/", 1)
        kv_path = path_parts[0] if path_parts else mount_point
        response = client.secrets.kv.v2.read_secret_version(
            path=kv_path,
            mount_point=mount_point,
        )
        secrets = response["data"]["data"]
        if not isinstance(secrets, dict):
            logger.warning("Vault secret at %r is not a dict — skipping", secret_path)
            return {}
        logger.info("Loaded %d secrets from Vault path=%r", len(secrets), secret_path)
        return {str(k): str(v) for k, v in secrets.items()}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load Vault secret at %r: %s", secret_path, exc)
        return {}
