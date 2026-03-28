"""Policy Repository — immutable append-only storage for policy bundles.

Design rules (CA Phase 5B mandate):
- policy_versions rows are NEVER updated or deleted. History is permanent.
- policy_assignments tracks the "active" pointer per (policy_type, environment).
- policy_audit_log records every evaluation decision. Append-only.
- Pushed by control plane service account only (enforced at API layer).

Semantic versioning: semver string "vX.Y.Z" split into integer columns
for efficient range queries (e.g., list all major=2 versions).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query, scalar

logger = get_logger("policy_repository")

# Policy type constants
POLICY_RBAC          = "rbac"
POLICY_TENANT        = "tenant_isolation"
POLICY_DEPLOYMENT    = "deployment_gate"
POLICY_DATA_LINEAGE  = "data_lineage"
POLICY_FEDERATION    = "federation"

# Decision constants for audit log
DECISION_ALLOW = "allow"
DECISION_DENY  = "deny"
DECISION_ERROR = "error"


# ── Semver helpers ─────────────────────────────────────────────────────────────

def _parse_semver(semver: str) -> tuple[int, int, int]:
    """Parse 'vX.Y.Z' or 'X.Y.Z' into (major, minor, patch)."""
    s = semver.lstrip("v")
    parts = s.split(".")
    try:
        return (int(parts[0]), int(parts[1]), int(parts[2]))
    except (IndexError, ValueError):
        raise ValueError(f"Invalid semver: {semver!r} — expected vX.Y.Z")


def _bundle_hash(content: dict[str, Any] | str) -> str:
    """SHA-256 hash of the policy bundle content."""
    raw = json.dumps(content, sort_keys=True) if isinstance(content, dict) else content
    return hashlib.sha256(raw.encode()).hexdigest()


# ── Policy version CRUD (append-only writes) ──────────────────────────────────

def push_policy_version(
    policy_type: str,
    semver: str,
    content: dict[str, Any] | str,
    *,
    pushed_by: str = "control_plane",
    environment: str = "all",
    description: str | None = None,
) -> str:
    """Append a new policy version. Returns policy_id.

    Raises ValueError if the semver already exists for this policy_type +
    environment + tenant combination (idempotent push is allowed if hash matches).
    """
    major, minor, patch = _parse_semver(semver)
    content_str = json.dumps(content, sort_keys=True) if isinstance(content, dict) else content
    bundle_hash = _bundle_hash(content_str)
    policy_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()
    conn = get_connection()

    # Idempotency: if exact hash already stored for this type+env, return existing id
    existing = scalar(
        execute(
            conn,
            "SELECT policy_id FROM policy_versions "
            "WHERE policy_type=? AND environment=? AND tenant_id=? AND bundle_hash=?",
            (policy_type, environment, tenant_id, bundle_hash),
        ).fetchone(),
        "policy_id",
    )
    if existing:
        logger.info("Policy version already exists (idempotent): %s", existing)
        return str(existing)

    # Reject if semver already taken (different content)
    semver_taken = scalar(
        execute(
            conn,
            "SELECT policy_id FROM policy_versions "
            "WHERE policy_type=? AND environment=? AND tenant_id=? "
            "AND semver_major=? AND semver_minor=? AND semver_patch=?",
            (policy_type, environment, tenant_id, major, minor, patch),
        ).fetchone(),
        "policy_id",
    )
    if semver_taken:
        raise ValueError(
            f"semver {semver} already exists for policy_type={policy_type!r} "
            f"env={environment!r} with different content"
        )

    execute(
        conn,
        """
        INSERT INTO policy_versions
        (policy_id, policy_type, semver, semver_major, semver_minor, semver_patch,
         bundle_hash, bundle_size, content_json, pushed_by, environment,
         description, tenant_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            policy_id, policy_type, semver, major, minor, patch,
            bundle_hash, len(content_str), content_str,
            pushed_by, environment, description, tenant_id, now,
        ),
    )
    conn.commit()
    logger.info(
        "Policy pushed: type=%s version=%s id=%s env=%s",
        policy_type, semver, policy_id[:8], environment,
    )
    return policy_id


def activate_policy_version(
    policy_type: str,
    policy_id: str,
    *,
    environment: str = "all",
    assigned_by: str = "control_plane",
) -> None:
    """Set a policy version as the active one for a type+environment."""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()

    # Verify the policy_id exists
    exists = scalar(
        execute(
            conn,
            "SELECT 1 AS present FROM policy_versions WHERE policy_id=? AND tenant_id=?",
            (policy_id, tenant_id),
        ).fetchone(),
        "present",
    )
    if not exists:
        raise ValueError(f"policy_id {policy_id!r} not found")

    execute(
        conn,
        """
        INSERT INTO policy_assignments
        (policy_type, environment, active_policy_id, assigned_by, assigned_at, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(policy_type, environment, tenant_id) DO UPDATE SET
            active_policy_id=excluded.active_policy_id,
            assigned_by=excluded.assigned_by,
            assigned_at=excluded.assigned_at
        """,
        (policy_type, environment, policy_id, assigned_by, now, tenant_id),
    )
    conn.commit()
    logger.info(
        "Policy activated: type=%s env=%s id=%s",
        policy_type, environment, policy_id[:8],
    )


def get_active_policy(
    policy_type: str,
    environment: str = "all",
) -> dict[str, Any] | None:
    """Return the active policy version record including content_json."""
    conn = get_connection()
    tenant_id = get_tenant_id()

    # Try exact environment match, then fall back to 'all'
    for env in [environment, "all"]:
        row = execute(
            conn,
            """
            SELECT pv.policy_id, pv.policy_type, pv.semver, pv.bundle_hash,
                   pv.content_json, pv.environment, pv.created_at, pv.pushed_by
            FROM policy_assignments pa
            JOIN policy_versions pv ON pa.active_policy_id = pv.policy_id
            WHERE pa.policy_type=? AND pa.environment=? AND pa.tenant_id=?
            """,
            (policy_type, env, tenant_id),
        ).fetchone()
        if row:
            if isinstance(row, dict):
                rec = dict(row)
            else:
                cols = ["policy_id", "policy_type", "semver", "bundle_hash",
                        "content_json", "environment", "created_at", "pushed_by"]
                rec = dict(zip(cols, row))
            if rec.get("content_json"):
                try:
                    rec["content"] = json.loads(rec["content_json"])
                except Exception:
                    rec["content"] = None
            return rec
    return None


def list_policy_versions(
    policy_type: str | None = None,
    environment: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List policy versions, newest first."""
    filters, params = ["tenant_id=?"], [get_tenant_id()]
    if policy_type:
        filters.append("policy_type=?"); params.append(policy_type)
    if environment:
        filters.append("environment=?"); params.append(environment)
    where = "WHERE " + " AND ".join(filters)
    conn = get_connection()
    frame = read_sql_query(
        f"SELECT policy_id, policy_type, semver, bundle_hash, bundle_size, "
        f"pushed_by, environment, description, created_at "
        f"FROM policy_versions {where} "
        f"ORDER BY semver_major DESC, semver_minor DESC, semver_patch DESC "
        f"LIMIT {int(limit)}",
        conn,
        params=tuple(params),
    )
    return frame.to_dict("records")


# ── Policy evaluation audit log (append-only) ─────────────────────────────────

def record_policy_decision(
    policy_id: str,
    policy_type: str,
    decision: str,
    *,
    input_hash: str | None = None,
    actor_id: str | None = None,
    actor_role: str | None = None,
    resource: str | None = None,
    action: str | None = None,
    reason: str | None = None,
) -> None:
    """Append a policy evaluation decision to the immutable audit log with hash chaining."""
    try:
        conn = get_connection()
        now = datetime.now(timezone.utc).isoformat()
        tenant_id = get_tenant_id()
        record = {
            "policy_id": policy_id, "policy_type": policy_type, "decision": decision,
            "input_hash": input_hash, "actor_id": actor_id, "actor_role": actor_role,
            "resource": resource, "action": action, "reason": reason,
            "tenant_id": tenant_id, "evaluated_at": now,
        }
        # Compute hash chain
        try:
            from app.services.audit_chain import compute_next_chain_hash
            chain_hash = compute_next_chain_hash("policy_audit_log", record)
        except Exception:
            chain_hash = None

        execute(
            conn,
            """
            INSERT INTO policy_audit_log
            (policy_id, policy_type, decision, input_hash, actor_id, actor_role,
             resource, action, reason, tenant_id, evaluated_at, chain_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                policy_id, policy_type, decision, input_hash,
                actor_id, actor_role, resource, action, reason,
                tenant_id, now, chain_hash,
            ),
        )
        conn.commit()
    except Exception as exc:
        logger.warning("Failed to record policy decision: %s", exc)


def get_policy_audit_log(
    policy_id: str | None = None,
    actor_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Query the policy audit log (read-only)."""
    filters, params = ["tenant_id=?"], [get_tenant_id()]
    if policy_id:
        filters.append("policy_id=?"); params.append(policy_id)
    if actor_id:
        filters.append("actor_id=?"); params.append(actor_id)
    where = "WHERE " + " AND ".join(filters)
    conn = get_connection()
    frame = read_sql_query(
        f"SELECT policy_id, policy_type, decision, actor_id, actor_role, "
        f"resource, action, reason, evaluated_at "
        f"FROM policy_audit_log {where} "
        f"ORDER BY evaluated_at DESC LIMIT {int(limit)}",
        conn,
        params=tuple(params),
    )
    return frame.to_dict("records")
