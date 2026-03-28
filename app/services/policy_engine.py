"""Policy Engine — OPA bundle server (connected) + Python fallback (air-gap).

CA Architecture Decision 2.5.3 (Phase 5B):
  - Connected environments: OPA sidecar / bundle server (primary)
  - Air-gap / edge: in-process Python evaluation using cached policy bundles
  - Every decision is recorded in the immutable policy_audit_log

Calling pattern:
    from app.services.policy_engine import evaluate_policy, PolicyDecision

    decision = evaluate_policy(
        policy_type="rbac",
        input_data={"role": "analyst", "resource": "narratives", "action": "read"},
        actor_id=api_key,
        actor_role="analyst",
        resource="narratives",
        action="read",
    )
    if not decision.allow:
        raise PermissionError(decision.reason)
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Any

from app.services.logger import get_logger
from app.storage.policy_repository import (
    DECISION_ALLOW,
    DECISION_DENY,
    DECISION_ERROR,
    POLICY_RBAC,
    POLICY_TENANT,
    POLICY_DEPLOYMENT,
    POLICY_DATA_LINEAGE,
    POLICY_FEDERATION,
    get_active_policy,
    record_policy_decision,
)

logger = get_logger("policy_engine")

OPA_URL = os.environ.get("OPA_URL")  # e.g. http://localhost:8181
APP_ENV = os.environ.get("APP_ENV", "cloud")


# ── Result type ────────────────────────────────────────────────────────────────

@dataclass
class PolicyDecision:
    allow: bool
    reason: str = ""
    policy_id: str = ""
    policy_type: str = ""
    evaluated_by: str = "python"  # "opa" | "python" | "default"
    metadata: dict[str, Any] = field(default_factory=dict)


# ── OPA evaluation (connected environments) ───────────────────────────────────

def _evaluate_opa(
    policy_type: str,
    input_data: dict[str, Any],
    policy_id: str,
) -> PolicyDecision | None:
    """Send input to OPA sidecar. Returns None if OPA is unavailable."""
    if not OPA_URL:
        return None
    try:
        import urllib.request
        opa_path = f"/v1/data/nos/{policy_type}/allow"
        url = OPA_URL.rstrip("/") + opa_path
        payload = json.dumps({"input": input_data}).encode()
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            body = json.loads(resp.read())
        allow = bool(body.get("result", False))
        return PolicyDecision(
            allow=allow,
            reason="opa" if allow else "opa:denied",
            policy_id=policy_id,
            policy_type=policy_type,
            evaluated_by="opa",
        )
    except Exception as exc:
        logger.debug("OPA unavailable: %s", exc)
        return None


# ── In-process Python fallback evaluators ────────────────────────────────────

def _eval_rbac(input_data: dict[str, Any], content: dict[str, Any] | None) -> tuple[bool, str]:
    """Evaluate RBAC policy in-process."""
    role     = input_data.get("role", "")
    resource = input_data.get("resource", "")
    action   = input_data.get("action", "")

    if not content:
        # Fallback: check using in-memory rbac module
        try:
            from app.services.rbac import has_permission
            allowed = has_permission(role, resource, action)
            return allowed, ("rbac:allowed" if allowed else "rbac:denied")
        except Exception:
            pass
        return False, "rbac:no-policy"

    permissions = content.get("permissions", {})
    role_perms = permissions.get(role, {})
    resources = role_perms.get(resource, role_perms.get("*", []))
    allowed = action in resources or "*" in resources
    return allowed, ("rbac:allowed" if allowed else "rbac:denied")


def _eval_tenant_isolation(input_data: dict[str, Any], content: dict[str, Any] | None) -> tuple[bool, str]:
    """Evaluate tenant isolation policy."""
    token_tenant    = input_data.get("token_tenant_id", "")
    resource_tenant = input_data.get("resource_tenant_id", "")
    if not token_tenant or not resource_tenant:
        return False, "tenant:missing-claims"
    if token_tenant == resource_tenant:
        return True, "tenant:same-tenant"
    # Super-admin override
    role = input_data.get("role", "")
    if role == "super_admin":
        return True, "tenant:super-admin-override"
    return False, "tenant:cross-tenant-denied"


def _eval_deployment_gate(input_data: dict[str, Any], content: dict[str, Any] | None) -> tuple[bool, str]:
    """Four-eyes deployment gate: approver != author, status must be approved."""
    status      = input_data.get("approval_status", "")
    approver_id = input_data.get("approver_id", "")
    author_id   = input_data.get("author_id", "")
    if status != "approved":
        return False, "gate:not-approved"
    if approver_id == author_id:
        return False, "gate:self-approval"
    if not approver_id:
        return False, "gate:no-approver"
    return True, "gate:approved"


def _eval_data_lineage(input_data: dict[str, Any], content: dict[str, Any] | None) -> tuple[bool, str]:
    """Validate a lineage event has required fields."""
    required = ["source_type", "source_id", "target_type", "target_id", "operation"]
    missing = [f for f in required if not input_data.get(f)]
    if missing:
        return False, f"lineage:missing-fields:{','.join(missing)}"
    return True, "lineage:valid"


def _eval_federation(input_data: dict[str, Any], content: dict[str, Any] | None) -> tuple[bool, str]:
    """Validate federation signal type (CA: NTI_SCORE, ACTOR_RISK, NARRATIVE_FINGERPRINT only)."""
    allowed_types = {"NTI_SCORE", "ACTOR_RISK", "NARRATIVE_FINGERPRINT"}
    signal_type = input_data.get("signal_type", "")
    if signal_type not in allowed_types:
        return False, f"federation:signal-type-forbidden:{signal_type}"
    if input_data.get("raw_content"):
        return False, "federation:raw-content-forbidden"
    return True, "federation:allowed"


_PYTHON_EVALUATORS = {
    POLICY_RBAC:         _eval_rbac,
    POLICY_TENANT:       _eval_tenant_isolation,
    POLICY_DEPLOYMENT:   _eval_deployment_gate,
    POLICY_DATA_LINEAGE: _eval_data_lineage,
    POLICY_FEDERATION:   _eval_federation,
}


def _evaluate_python(
    policy_type: str,
    input_data: dict[str, Any],
    policy_id: str,
    content: dict[str, Any] | None,
) -> PolicyDecision:
    """Evaluate policy using in-process Python logic."""
    evaluator = _PYTHON_EVALUATORS.get(policy_type)
    if not evaluator:
        logger.debug("No Python evaluator for policy_type=%s — allowing by default", policy_type)
        return PolicyDecision(
            allow=True,
            reason="python:no-evaluator",
            policy_id=policy_id,
            policy_type=policy_type,
            evaluated_by="default",
        )
    try:
        allowed, reason = evaluator(input_data, content)
        return PolicyDecision(
            allow=allowed,
            reason=reason,
            policy_id=policy_id,
            policy_type=policy_type,
            evaluated_by="python",
        )
    except Exception as exc:
        logger.warning("Python policy evaluation error (type=%s): %s", policy_type, exc)
        return PolicyDecision(
            allow=False,
            reason=f"python:eval-error:{exc}",
            policy_id=policy_id,
            policy_type=policy_type,
            evaluated_by="python",
        )


# ── Public API ─────────────────────────────────────────────────────────────────

def evaluate_policy(
    policy_type: str,
    input_data: dict[str, Any],
    *,
    actor_id: str | None = None,
    actor_role: str | None = None,
    resource: str | None = None,
    action: str | None = None,
    record_audit: bool = True,
) -> PolicyDecision:
    """Evaluate a policy and return a PolicyDecision.

    Evaluation order:
    1. OPA sidecar (if OPA_URL is set and OPA is reachable)
    2. In-process Python fallback (air-gap / OPA down)

    The decision is always recorded in policy_audit_log (unless record_audit=False).
    """
    # Load active policy bundle for this type + environment
    policy_record = get_active_policy(policy_type, environment=APP_ENV)
    policy_id = policy_record["policy_id"] if policy_record else f"default:{policy_type}"
    content: dict[str, Any] | None = policy_record.get("content") if policy_record else None

    # Attempt OPA
    decision = _evaluate_opa(policy_type, input_data, policy_id)

    # Fall back to Python
    if decision is None:
        decision = _evaluate_python(policy_type, input_data, policy_id, content)

    # Audit log
    if record_audit:
        input_hash = hashlib.sha256(
            json.dumps(input_data, sort_keys=True).encode()
        ).hexdigest()[:16]
        record_policy_decision(
            policy_id=policy_id,
            policy_type=policy_type,
            decision=DECISION_ALLOW if decision.allow else DECISION_DENY,
            input_hash=input_hash,
            actor_id=actor_id,
            actor_role=actor_role,
            resource=resource,
            action=action,
            reason=decision.reason,
        )

    return decision


def evaluate_rbac(
    role: str,
    resource: str,
    action: str,
    actor_id: str | None = None,
) -> PolicyDecision:
    """Convenience wrapper for RBAC evaluation."""
    return evaluate_policy(
        POLICY_RBAC,
        {"role": role, "resource": resource, "action": action},
        actor_id=actor_id,
        actor_role=role,
        resource=resource,
        action=action,
    )


def evaluate_tenant_isolation(
    token_tenant_id: str,
    resource_tenant_id: str,
    role: str = "",
    actor_id: str | None = None,
) -> PolicyDecision:
    """Convenience wrapper for tenant isolation check."""
    return evaluate_policy(
        POLICY_TENANT,
        {
            "token_tenant_id":    token_tenant_id,
            "resource_tenant_id": resource_tenant_id,
            "role":               role,
        },
        actor_id=actor_id,
        actor_role=role,
        resource="tenant",
        action="access",
    )


def evaluate_deployment_gate(
    approval_status: str,
    approver_id: str,
    author_id: str,
    actor_id: str | None = None,
) -> PolicyDecision:
    """Convenience wrapper for four-eyes deployment gate."""
    return evaluate_policy(
        POLICY_DEPLOYMENT,
        {
            "approval_status": approval_status,
            "approver_id":     approver_id,
            "author_id":       author_id,
        },
        actor_id=actor_id,
        action="deploy",
        resource="deployment",
    )
