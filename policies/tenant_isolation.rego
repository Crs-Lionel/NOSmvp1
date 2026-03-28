package narrative.tenant

# Tenant isolation policy
#
# Input schema:
#   input.token_tenant_id    — tenant from authenticated JWT/API key
#   input.resource_tenant_id — tenant stamped on the requested resource
#   input.role               — caller's role

default allow = false

# super_admin can access any tenant
allow {
    input.role == "super_admin"
}

# Normal access: caller's tenant must match resource's tenant
allow {
    input.token_tenant_id == input.resource_tenant_id
    input.token_tenant_id != ""
}
