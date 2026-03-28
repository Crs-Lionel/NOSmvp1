package narrative.lineage

# Data lineage validation policy
#
# Input schema:
#   input.event — lineage event object with required fields

default valid = false

# A lineage event is valid if it has all required fields populated
valid {
    input.event.source_id != ""
    input.event.source_type != ""
    input.event.target_id != ""
    input.event.target_type != ""
    input.event.actor_id != ""
    input.event.operation != ""
}

# Known operation types
valid_operations := {
    "ingest", "cluster", "score", "label",
    "generate", "approve", "deploy", "embed",
    "dedup", "lineage_export",
}

valid_operation {
    valid_operations[input.event.operation]
}
