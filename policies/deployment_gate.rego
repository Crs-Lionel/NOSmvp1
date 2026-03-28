package narrative.deployment

# Deployment gate policy — four-eyes principle
#
# Input schema:
#   input.approval_status — string: pending | approved | rejected
#   input.approver_id     — string: ID of the approver
#   input.author_id       — string: ID of the content author
#   input.role            — string: caller role

default allow = false

# Deployment is allowed only when:
#   1. Content is approved
#   2. Approver is not the same person as the author (four-eyes)
allow {
    input.approval_status == "approved"
    input.approver_id != input.author_id
    input.approver_id != ""
    input.author_id != ""
}

# super_admin can bypass approval gate in emergency
allow {
    input.role == "super_admin"
    input.approval_status == "approved"
}

# Reason for denial (useful for audit logging)
deny_reason = "Content not yet approved" {
    input.approval_status != "approved"
}

deny_reason = "Four-eyes principle violated: approver and author are the same person" {
    input.approval_status == "approved"
    input.approver_id == input.author_id
}
