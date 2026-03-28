from app.storage.migrations import LATEST_SCHEMA_VERSION


POSTGRES_SCHEMA_STATEMENTS = [
    """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)
""",
    """
CREATE TABLE IF NOT EXISTS narratives (
    id BIGSERIAL PRIMARY KEY,
    source TEXT,
    content TEXT,
    author TEXT,
    url TEXT,
    sentiment TEXT,
    narrative_type TEXT,
    risk_score TEXT,
    target_entity TEXT,
    analysis TEXT,
    response TEXT,
    deployed INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
)
""",
    """
CREATE TABLE IF NOT EXISTS narrative_memory (
    id BIGSERIAL PRIMARY KEY,
    fingerprint TEXT,
    narrative_label TEXT,
    first_seen TIMESTAMPTZ,
    last_seen TIMESTAMPTZ,
    total_posts INTEGER,
    risk_level TEXT,
    velocity TEXT
)
""",
    """
CREATE TABLE IF NOT EXISTS narrative_events (
    event_id TEXT PRIMARY KEY,
    fingerprint TEXT,
    legacy_narrative_id BIGINT,
    platform TEXT,
    source TEXT,
    community TEXT,
    author TEXT,
    title TEXT,
    content TEXT,
    url TEXT,
    created_at TIMESTAMPTZ,
    language TEXT,
    analysis TEXT,
    metadata TEXT,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS collector_runs (
    id BIGSERIAL PRIMARY KEY,
    collector_name TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS event_queue (
    id BIGSERIAL PRIMARY KEY,
    queue_name TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS dead_letter_events (
    id BIGSERIAL PRIMARY KEY,
    queue_name TEXT NOT NULL,
    stage TEXT NOT NULL,
    payload TEXT NOT NULL,
    error_message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    actor_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    resource TEXT NOT NULL,
    detail TEXT,
    correlation_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS nti_weight_sets (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    weights TEXT NOT NULL,
    notes TEXT DEFAULT '',
    active INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001',
    UNIQUE (tenant_id, name)
)
""",
    """
CREATE TABLE IF NOT EXISTS prompt_framing_hints (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    format_type TEXT NOT NULL,
    framing_hint TEXT NOT NULL,
    test_id TEXT,
    winner_score DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS worker_state (
    worker_name TEXT PRIMARY KEY,
    worker_kind TEXT NOT NULL,
    queue_backend TEXT NOT NULL,
    status TEXT NOT NULL,
    heartbeat_at TIMESTAMPTZ NOT NULL,
    metadata TEXT NOT NULL
)
""",
    """
CREATE TABLE IF NOT EXISTS generated_narratives (
    id BIGSERIAL PRIMARY KEY,
    label TEXT NOT NULL,
    posts_json TEXT NOT NULL,
    actors_json TEXT NOT NULL,
    risk_level TEXT,
    velocity TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS generated_responses (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    response_text TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001',
    format_type TEXT NOT NULL DEFAULT 'default',
    approval_status TEXT NOT NULL DEFAULT 'PENDING',
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    edit_note TEXT,
    edited_text TEXT
)
""",
    """
CREATE TABLE IF NOT EXISTS content_formats (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    response_id BIGINT NOT NULL,
    format_type TEXT NOT NULL,
    content TEXT NOT NULL,
    word_count INTEGER,
    char_count INTEGER,
    quality_score DOUBLE PRECISION,
    approval_status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001',
    version INTEGER NOT NULL DEFAULT 0,
    edit_cycle_count INTEGER NOT NULL DEFAULT 0,
    generation_trace_json TEXT,
    factual_review_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
    factual_review_notes TEXT,
    strategy_id TEXT
)
""",
    """
CREATE TABLE IF NOT EXISTS approval_audit (
    id BIGSERIAL PRIMARY KEY,
    response_id BIGINT NOT NULL,
    content_format_id BIGINT,
    action TEXT NOT NULL,
    analyst_id TEXT NOT NULL DEFAULT 'analyst',
    note TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS response_deployments (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    response_id BIGINT NOT NULL,
    channel TEXT NOT NULL,
    deployment_status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    idempotency_key TEXT,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001',
    post_url TEXT,
    reach_estimate INTEGER,
    error_message TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    deployed_at TIMESTAMPTZ,
    delivery_proof_json TEXT
)
""",
    """
CREATE TABLE IF NOT EXISTS narrative_annotations (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    analyst_id TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS investigation_snapshots (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    analyst_id TEXT NOT NULL,
    title TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS response_runs (
    id BIGSERIAL PRIMARY KEY,
    narrative_id BIGINT NOT NULL,
    strategy_id TEXT NOT NULL DEFAULT 'rebuttal',
    mission_type TEXT,
    initiated_by TEXT NOT NULL,
    run_status TEXT NOT NULL DEFAULT 'PENDING',
    current_stage TEXT NOT NULL DEFAULT 'research_pack',
    research_pack_json TEXT,
    context_json TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMPTZ,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS response_run_stages (
    id BIGSERIAL PRIMARY KEY,
    run_id BIGINT NOT NULL,
    stage_name TEXT NOT NULL,
    stage_order INTEGER NOT NULL DEFAULT 0,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    stage_status TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    input_json TEXT,
    output_json TEXT,
    evaluation_json TEXT,
    diagnosis_json TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMPTZ,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    """
CREATE TABLE IF NOT EXISTS response_run_components (
    id BIGSERIAL PRIMARY KEY,
    run_id BIGINT NOT NULL,
    stage_name TEXT NOT NULL,
    component_type TEXT NOT NULL,
    component_key TEXT NOT NULL,
    content TEXT NOT NULL,
    score_json TEXT,
    failure_reasons_json TEXT,
    source_stage_id BIGINT,
    version INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
)
""",
    "CREATE INDEX IF NOT EXISTS idx_narratives_created_at ON narratives(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_narratives_source ON narratives(source)",
    "CREATE INDEX IF NOT EXISTS idx_events_created_at ON narrative_events(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_events_platform ON narrative_events(platform)",
    "CREATE INDEX IF NOT EXISTS idx_memory_label ON narrative_memory(narrative_label)",
    "CREATE INDEX IF NOT EXISTS idx_events_fingerprint ON narrative_events(fingerprint)",
    "CREATE INDEX IF NOT EXISTS idx_events_legacy_narrative_id ON narrative_events(legacy_narrative_id)",
    "CREATE INDEX IF NOT EXISTS idx_events_tenant ON narrative_events(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_collector_runs_finished_at ON collector_runs(finished_at)",
    "CREATE INDEX IF NOT EXISTS idx_collector_runs_status ON collector_runs(status)",
    "CREATE INDEX IF NOT EXISTS idx_collector_runs_tenant ON collector_runs(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_event_queue_name_id ON event_queue(queue_name, id)",
    "CREATE INDEX IF NOT EXISTS idx_event_queue_tenant_queue_id ON event_queue(tenant_id, queue_name, id)",
    "CREATE INDEX IF NOT EXISTS idx_dead_letter_created_at ON dead_letter_events(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_dead_letter_events_tenant ON dead_letter_events(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON audit_log(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_audit_log_tenant ON audit_log(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_nti_weight_sets_tenant_active ON nti_weight_sets(tenant_id, active)",
    "CREATE INDEX IF NOT EXISTS idx_prompt_framing_hints_tenant_narrative ON prompt_framing_hints(tenant_id, narrative_id)",
    "CREATE INDEX IF NOT EXISTS idx_generated_narratives_tenant ON generated_narratives(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_generated_responses_tenant ON generated_responses(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_content_formats_tenant ON content_formats(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_response_deployments_tenant ON response_deployments(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_narrative_annotations_tenant_narrative ON narrative_annotations(tenant_id, narrative_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_investigation_snapshots_tenant_narrative ON investigation_snapshots(tenant_id, narrative_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_response_runs_tenant_narrative ON response_runs(tenant_id, narrative_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_response_run_stages_tenant_run ON response_run_stages(tenant_id, run_id, stage_order, started_at)",
    "CREATE INDEX IF NOT EXISTS idx_response_run_components_tenant_run ON response_run_components(tenant_id, run_id, component_type, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_approval_audit_tenant ON approval_audit(tenant_id)",
    """
CREATE OR REPLACE VIEW activity_stream AS
SELECT
    CAST(n.id AS TEXT) AS record_id,
    'narratives' AS storage_table,
    NULL::TEXT AS platform,
    n.source,
    NULL::TEXT AS community,
    n.author,
    NULL::TEXT AS title,
    n.content,
    n.url,
    n.created_at,
    NULL::TEXT AS language,
    n.analysis,
    '00000000-0000-0000-0000-000000000001'::TEXT AS tenant_id
FROM narratives n
LEFT JOIN narrative_events e
    ON e.legacy_narrative_id = n.id
WHERE e.legacy_narrative_id IS NULL
UNION ALL
SELECT
    event_id AS record_id,
    'narrative_events' AS storage_table,
    platform,
    source,
    community,
    author,
    title,
    content,
    url,
    created_at,
    language,
    analysis,
    COALESCE(tenant_id, '00000000-0000-0000-0000-000000000001') AS tenant_id
FROM narrative_events
""",
]


def bootstrap_postgres_schema(cursor, execute):
    for statement in POSTGRES_SCHEMA_STATEMENTS:
        execute(cursor, statement)

    execute(
        cursor,
        """
        INSERT INTO schema_meta (key, value)
        VALUES ('schema_version', ?)
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """,
        (str(LATEST_SCHEMA_VERSION),),
    )
