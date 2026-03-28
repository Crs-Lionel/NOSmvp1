"""Tenant provisioning automation.

Creates a new tenant with:
  - Isolated API keys (viewer + operator + admin)
  - Per-tenant secrets path in Vault or AWS SSM
  - K8s namespace (if --k8s flag is set)
  - Initial RBAC role assignments

Usage:
    python scripts/provision_tenant.py --tenant-id acme --name "ACME Corp" [--k8s] [--dry-run]

Options:
    --tenant-id   Short ID used in DB, namespaces, and secrets paths (e.g. "acme")
    --name        Human-readable tenant name
    --k8s         Also create a Kubernetes namespace for this tenant
    --dry-run     Print what would be done without writing anything
    --secrets     Secrets backend: env | vault | aws (default: env)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _generate_key(prefix: str, tenant_id: str) -> str:
    """Generate a cryptographically secure API key."""
    token = secrets.token_urlsafe(32)
    return f"nos_{prefix}_{tenant_id}_{token}"


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def provision_tenant(
    tenant_id: str,
    name: str,
    dry_run: bool = False,
    k8s: bool = False,
    secrets_backend: str = "env",
) -> dict:
    """Provision a new tenant. Returns provisioning summary."""
    print(f"\n[NOS] Provisioning tenant: {tenant_id!r} ({name})")
    print(f"      Dry run: {dry_run} | K8s: {k8s} | Secrets: {secrets_backend}\n")

    # Generate API keys
    viewer_key   = _generate_key("viewer",   tenant_id)
    operator_key = _generate_key("operator", tenant_id)
    admin_key    = _generate_key("admin",    tenant_id)

    keys = {
        "viewer":   viewer_key,
        "operator": operator_key,
        "admin":    admin_key,
    }

    summary = {
        "tenant_id":    tenant_id,
        "name":         name,
        "keys":         {role: k[:20] + "..." for role, k in keys.items()},
        "key_hashes":   {role: _hash_key(k) for role, k in keys.items()},
        "dry_run":      dry_run,
        "steps":        [],
    }

    # ── Step 1: DB writes ──────────────────────────────────────────────────
    if not dry_run:
        try:
            from app.services.rbac import assign_key_role
            from app.services.tenant_context import DEFAULT_TENANT_ID

            for role, key in keys.items():
                assign_key_role(key, role, tenant_id=tenant_id, description=f"{name} {role} key")
                print(f"  [DB] Assigned role={role} for tenant={tenant_id}")

            summary["steps"].append("db_keys_assigned")
        except Exception as exc:
            print(f"  [ERROR] DB key assignment failed: {exc}")
    else:
        print(f"  [DRY RUN] Would assign 3 keys (viewer/operator/admin) for tenant={tenant_id}")
        summary["steps"].append("db_keys_assigned (dry-run)")

    # ── Step 2: Secrets backend ────────────────────────────────────────────
    if secrets_backend == "vault":
        _provision_vault_secrets(tenant_id, keys, dry_run, summary)
    elif secrets_backend == "aws":
        _provision_aws_secrets(tenant_id, keys, dry_run, summary)
    else:
        print(f"  [ENV] Keys printed below — store securely:")
        for role, key in keys.items():
            print(f"        {role.upper()}_API_KEY={key}")
        summary["steps"].append("env_keys_printed")

    # ── Step 3: Kubernetes namespace (optional) ────────────────────────────
    if k8s:
        _provision_k8s_namespace(tenant_id, name, dry_run, summary)

    print(f"\n[NOS] Tenant '{tenant_id}' provisioned.\n")
    return summary


def _provision_vault_secrets(tenant_id: str, keys: dict, dry_run: bool, summary: dict) -> None:
    vault_addr  = os.environ.get("VAULT_ADDR", "http://vault:8200")
    vault_token = os.environ.get("VAULT_TOKEN", "")
    path = f"secret/narrative-os/tenants/{tenant_id}"

    print(f"  [VAULT] Writing secrets to {vault_addr} at path: {path}")
    if dry_run:
        summary["steps"].append(f"vault_secrets (dry-run): {path}")
        return

    try:
        import hvac
        client = hvac.Client(url=vault_addr, token=vault_token)
        client.secrets.kv.v2.create_or_update_secret(
            path=f"tenants/{tenant_id}",
            mount_point="secret",
            secret={
                "tenant_id":   tenant_id,
                "viewer_key":   keys["viewer"],
                "operator_key": keys["operator"],
                "admin_key":    keys["admin"],
            },
        )
        print(f"  [VAULT] Secrets written at {path}")
        summary["steps"].append(f"vault_secrets: {path}")
    except ImportError:
        print("  [VAULT] hvac not installed — skipping Vault write. Run: pip install hvac")
    except Exception as exc:
        print(f"  [VAULT] Failed: {exc}")


def _provision_aws_secrets(tenant_id: str, keys: dict, dry_run: bool, summary: dict) -> None:
    region      = os.environ.get("AWS_REGION", "us-east-1")
    secret_name = f"narrative-os/tenants/{tenant_id}"

    print(f"  [AWS] Writing secret: {secret_name} in region {region}")
    if dry_run:
        summary["steps"].append(f"aws_secrets (dry-run): {secret_name}")
        return

    try:
        import boto3, json
        client = boto3.client("secretsmanager", region_name=region)
        client.create_secret(
            Name=secret_name,
            Description=f"Narrative OS API keys for tenant {tenant_id}",
            SecretString=json.dumps({
                "tenant_id":   tenant_id,
                "viewer_key":   keys["viewer"],
                "operator_key": keys["operator"],
                "admin_key":    keys["admin"],
            }),
        )
        print(f"  [AWS] Secret created: {secret_name}")
        summary["steps"].append(f"aws_secrets: {secret_name}")
    except ImportError:
        print("  [AWS] boto3 not installed — skipping. Run: pip install boto3")
    except Exception as exc:
        print(f"  [AWS] Failed: {exc}")


def _provision_k8s_namespace(tenant_id: str, name: str, dry_run: bool, summary: dict) -> None:
    namespace = f"nos-tenant-{tenant_id}"
    print(f"  [K8S] Creating namespace: {namespace}")
    if dry_run:
        print(f"  [K8S DRY RUN] kubectl create namespace {namespace}")
        summary["steps"].append(f"k8s_namespace (dry-run): {namespace}")
        return

    import subprocess
    try:
        subprocess.run(
            ["kubectl", "create", "namespace", namespace],
            check=True, capture_output=True, text=True,
        )
        # Label the namespace for NetworkPolicy selectors
        subprocess.run(
            ["kubectl", "label", "namespace", namespace,
             f"nos.tenant={tenant_id}", f"nos.tenant-name={name}"],
            check=True, capture_output=True, text=True,
        )
        print(f"  [K8S] Namespace {namespace} created and labelled")
        summary["steps"].append(f"k8s_namespace: {namespace}")
    except FileNotFoundError:
        print("  [K8S] kubectl not found — skipping namespace creation")
    except subprocess.CalledProcessError as exc:
        if "AlreadyExists" in (exc.stderr or ""):
            print(f"  [K8S] Namespace {namespace} already exists — skipping")
        else:
            print(f"  [K8S] Failed: {exc.stderr}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision a new NOS tenant")
    parser.add_argument("--tenant-id",  required=True, help="Short tenant ID (e.g. acme)")
    parser.add_argument("--name",       required=True, help="Human-readable tenant name")
    parser.add_argument("--k8s",        action="store_true", help="Create K8s namespace")
    parser.add_argument("--dry-run",    action="store_true", help="Print actions without executing")
    parser.add_argument("--secrets",    default="env", choices=["env", "vault", "aws"],
                        help="Secrets backend (default: env)")
    args = parser.parse_args()

    summary = provision_tenant(
        tenant_id=args.tenant_id,
        name=args.name,
        dry_run=args.dry_run,
        k8s=args.k8s,
        secrets_backend=args.secrets,
    )

    print("Summary:")
    for step in summary["steps"]:
        print(f"  ✓ {step}")


if __name__ == "__main__":
    main()
