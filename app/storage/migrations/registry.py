from app.storage.migrations.migration_0001_initial import apply as apply_0001
from app.storage.migrations.migration_0002_event_analysis_and_fingerprint import (
    apply as apply_0002,
)
from app.storage.migrations.migration_0003_activity_stream_view import (
    apply as apply_0003,
)
from app.storage.migrations.migration_0004_backfill_legacy_narratives import (
    apply as apply_0004,
)
from app.storage.migrations.migration_0005_collector_run_history import (
    apply as apply_0005,
)
from app.storage.migrations.migration_0006_event_queue import apply as apply_0006
from app.storage.migrations.migration_0007_dead_letter_queue import (
    apply as apply_0007,
)
from app.storage.migrations.migration_0008_audit_and_worker_state import (
    apply as apply_0008,
)
from app.storage.migrations.migration_0009_narrative_ops import apply as apply_0009
from app.storage.migrations.migration_0010_data_retention import apply as apply_0010
from app.storage.migrations.migration_0011_entities import apply as apply_0011
from app.storage.migrations.migration_0012_vdem import apply as apply_0012
from app.storage.migrations.migration_0013_vparty import apply as apply_0013
from app.storage.migrations.migration_0014_source_reliability import apply as apply_0014
from app.storage.migrations.migration_0015_nti import apply as apply_0015
from app.storage.migrations.migration_0016_campaigns import apply as apply_0016
from app.storage.migrations.migration_0017_ontology import apply as apply_0017
from app.storage.migrations.migration_0018_actor_registry import apply as apply_0018
from app.storage.migrations.migration_0019_lifecycle_and_briefs import apply as apply_0019
from app.storage.migrations.migration_0020_deployment_m3 import apply as apply_0020
from app.storage.migrations.migration_0021_m4_measure import apply as apply_0021
from app.storage.migrations.migration_0022_multi_tenant import apply as apply_0022
from app.storage.migrations.migration_0023_measure_completeness import apply as apply_0023
from app.storage.migrations.migration_0024_ontology_v2 import apply as apply_0024
from app.storage.migrations.migration_0025_location_psych import apply as apply_0025
from app.storage.migrations.migration_0026_action_nodes import apply as apply_0026
from app.storage.migrations.migration_0027_event_nodes import apply as apply_0027
from app.storage.migrations.migration_0028_actor_embeddings import apply as apply_0028
from app.storage.migrations.migration_0029_ontology_tenant import apply as apply_0029
from app.storage.migrations.migration_0030_activity_stream_tenant import (
    apply as apply_0030,
)
from app.storage.migrations.migration_0031_shared_analytics_tenant import (
    apply as apply_0031,
)
from app.storage.migrations.migration_0032_actor_campaign_tenant import (
    apply as apply_0032,
)
from app.storage.migrations.migration_0033_operational_tenant import (
    apply as apply_0033,
)
from app.storage.migrations.migration_0034_measure_side_tables_tenant import (
    apply as apply_0034,
)
from app.storage.migrations.migration_0035_nti_feedback_tenant import (
    apply as apply_0035,
)
from app.storage.migrations.migration_0036_nti_weight_sets_tenant import (
    apply as apply_0036,
)
from app.storage.migrations.migration_0037_prompt_framing_hints_schema import (
    apply as apply_0037,
)
from app.storage.migrations.migration_0038_approval_expiry import apply as apply_0038
from app.storage.migrations.migration_0039_dsar_audit import apply as apply_0039
from app.storage.migrations.migration_0040_deployment_idempotency import (
    apply as apply_0040,
)
from app.storage.migrations.migration_0041_approval_versioning import (
    apply as apply_0041,
)
from app.storage.migrations.migration_0042_approval_edit_cycles import (
    apply as apply_0042,
)
from app.storage.migrations.migration_0043_data_lineage import apply as apply_0043
from app.storage.migrations.migration_0044_rbac import apply as apply_0044
from app.storage.migrations.migration_0045_deployment_registry import apply as apply_0045
from app.storage.migrations.migration_0046_policy_versions import apply as apply_0046
from app.storage.migrations.migration_0047_telemetry_and_ops import apply as apply_0047
from app.storage.migrations.migration_0048_audit_integrity import apply as apply_0048
from app.storage.migrations.migration_0049_federation import apply as apply_0049
from app.storage.migrations.migration_0050_deployment_preflight_and_proof import (
    apply as apply_0050,
)
from app.storage.migrations.migration_0051_response_governance import (
    apply as apply_0051,
)
from app.storage.migrations.migration_0052_investigation_workspace import (
    apply as apply_0052,
)
from app.storage.migrations.migration_0053_response_runs import (
    apply as apply_0053,
)
from app.storage.migrations.migration_0054_response_run_components import (
    apply as apply_0054,
)


MIGRATIONS = {
    1: apply_0001,
    2: apply_0002,
    3: apply_0003,
    4: apply_0004,
    5: apply_0005,
    6: apply_0006,
    7: apply_0007,
    8: apply_0008,
    9: apply_0009,
    10: apply_0010,
    11: apply_0011,
    12: apply_0012,
    13: apply_0013,
    14: apply_0014,
    15: apply_0015,
    16: apply_0016,
    17: apply_0017,
    18: apply_0018,
    19: apply_0019,
    20: apply_0020,
    21: apply_0021,
    22: apply_0022,
    23: apply_0023,
    24: apply_0024,
    25: apply_0025,
    26: apply_0026,
    27: apply_0027,
    28: apply_0028,
    29: apply_0029,
    30: apply_0030,
    31: apply_0031,
    32: apply_0032,
    33: apply_0033,
    34: apply_0034,
    35: apply_0035,
    36: apply_0036,
    37: apply_0037,
    38: apply_0038,
    39: apply_0039,
    40: apply_0040,
    41: apply_0041,
    42: apply_0042,
    43: apply_0043,
    44: apply_0044,
    45: apply_0045,
    46: apply_0046,
    47: apply_0047,
    48: apply_0048,
    49: apply_0049,
    50: apply_0050,
    51: apply_0051,
    52: apply_0052,
    53: apply_0053,
    54: apply_0054,
}

LATEST_SCHEMA_VERSION = max(MIGRATIONS)
