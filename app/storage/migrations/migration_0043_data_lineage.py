"""Migration 0043 — data lineage tracking table.

Records provenance for every significant object in the pipeline:
  collector → raw_event → narrative → nti_score → response → deployment

Each row captures:
  - source_type / source_id   : the upstream object (e.g. "collector_run" / run_id)
  - target_type / target_id   : the downstream object (e.g. "narrative" / narrative_id)
  - operation                 : what was done (ingest, cluster, score, generate, deploy, ...)
  - actor_id                  : the service/user that performed the operation
  - trace_id / correlation_id : links to distributed trace
  - tenant_id                 : multi-tenant isolation
  - created_at                : wall-clock timestamp
  - metadata                  : JSON blob for extra context
"""


def apply(cursor) -> None:
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS data_lineage (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            source_type     TEXT NOT NULL,
            source_id       TEXT NOT NULL,
            target_type     TEXT NOT NULL,
            target_id       TEXT NOT NULL,
            operation       TEXT NOT NULL,
            actor_id        TEXT NOT NULL DEFAULT 'system',
            trace_id        TEXT,
            correlation_id  TEXT,
            tenant_id       TEXT NOT NULL DEFAULT 'default',
            metadata        TEXT,
            created_at      TEXT NOT NULL
        )
    """)
    # Indexes for common query patterns
    _idx(cursor, "idx_lineage_target",      "data_lineage", "target_type, target_id")
    _idx(cursor, "idx_lineage_source",      "data_lineage", "source_type, source_id")
    _idx(cursor, "idx_lineage_trace",       "data_lineage", "trace_id")
    _idx(cursor, "idx_lineage_tenant_time", "data_lineage", "tenant_id, created_at")
    _idx(cursor, "idx_lineage_operation",   "data_lineage", "operation, created_at")


def _idx(cursor, name: str, table: str, cols: str) -> None:
    try:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
    except Exception:
        pass
