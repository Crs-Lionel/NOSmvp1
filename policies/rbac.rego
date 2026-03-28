package narrative.rbac

# Role-Based Access Control for Narrative OS
#
# Input schema:
#   input.role      — string: viewer | analyst | operator | admin | super_admin
#   input.resource  — string: narratives | nti_scores | actor_graph | deployments |
#                             approvals | audit_logs | calibration | lineage |
#                             briefs | responses | workers | metrics
#   input.action    — string: read | write | approve | deploy | export | admin

default allow = false

# super_admin bypasses all checks
allow {
    input.role == "super_admin"
}

# Role → (resource, action) permission matrix
permissions := {
    "viewer": {
        "narratives":  {"read"},
        "nti_scores":  {"read"},
        "actor_graph": {"read"},
        "deployments": {"read"},
    },
    "analyst": {
        "narratives":   {"read"},
        "nti_scores":   {"read"},
        "actor_graph":  {"read"},
        "deployments":  {"read"},
        "calibration":  {"read", "write"},
        "audit_logs":   {"export"},
        "lineage":      {"read"},
        "briefs":       {"read", "export"},
    },
    "operator": {
        "narratives":   {"read"},
        "nti_scores":   {"read"},
        "actor_graph":  {"read"},
        "deployments":  {"read", "deploy"},
        "approvals":    {"read", "approve"},
        "calibration":  {"read", "write"},
        "audit_logs":   {"export"},
        "lineage":      {"read"},
        "briefs":       {"read", "export"},
        "responses":    {"write"},
    },
    "admin": {
        "narratives":   {"read", "write"},
        "nti_scores":   {"read"},
        "actor_graph":  {"read", "write"},
        "deployments":  {"read", "deploy"},
        "approvals":    {"read", "approve"},
        "calibration":  {"read", "write"},
        "audit_logs":   {"read", "export"},
        "lineage":      {"read"},
        "briefs":       {"read", "export"},
        "responses":    {"write"},
        "workers":      {"read", "write"},
        "metrics":      {"read"},
    },
}

allow {
    role_perms := permissions[input.role]
    resource_perms := role_perms[input.resource]
    resource_perms[input.action]
}
