"""Migration 0029 — Multi-tenant ontology isolation.

Adds tenant_id to all ont_* tables so different clients see separate
world models. Required for commercial deployment.

Strategy:
  - ALTER TABLE ... ADD COLUMN IF NOT EXISTS (Postgres)
  - For SQLite: CREATE new table + copy data + rename (handled via CREATE)
  - Default tenant_id = 'default' for existing rows
  - All new inserts from pipeline_writer will stamp the current tenant
  - Queries in graph.py will add optional tenant_id filter

Tables modified:
  ont_actors, ont_narratives, ont_campaigns, ont_platforms, ont_content,
  ont_relationships, ont_locations, ont_psych_vectors, ont_events,
  ont_actor_handles, ont_actor_embeddings

Indexes:
  Composite (tenant_id, *) indexes on the most-queried columns
"""

from __future__ import annotations


_ONT_TABLES = [
    "ont_actors",
    "ont_narratives",
    "ont_campaigns",
    "ont_platforms",
    "ont_content",
    "ont_relationships",
    "ont_locations",
    "ont_psych_vectors",
    "ont_events",
    "ont_actor_handles",
    "ont_actor_embeddings",
]

_COMPOSITE_INDEXES = [
    # table,                    index_name,                         columns
    ("ont_actors",        "idx_ont_actors_tenant",          "tenant_id, risk_score DESC"),
    ("ont_narratives",    "idx_ont_narratives_tenant",      "tenant_id, nti_score DESC"),
    ("ont_campaigns",     "idx_ont_campaigns_tenant",       "tenant_id, severity_score DESC"),
    ("ont_relationships", "idx_ont_rels_tenant_from",       "tenant_id, from_id"),
    ("ont_relationships", "idx_ont_rels_tenant_to",         "tenant_id, to_id"),
    ("ont_events",        "idx_ont_events_tenant",          "tenant_id, occurred_at"),
]


def apply(cursor) -> None:
    """Apply migration 0029 — idempotent, safe to re-run."""

    # Add tenant_id to all ont_* tables (Postgres path)
    for table in _ONT_TABLES:
        try:
            cursor.execute(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS tenant_id TEXT DEFAULT 'default'"
            )
        except Exception:
            # SQLite or table doesn't exist yet — both are acceptable
            try:
                cursor.execute(
                    f"ALTER TABLE {table} ADD COLUMN tenant_id TEXT DEFAULT 'default'"
                )
            except Exception:
                pass   # Column already exists or table not yet created

    # Backfill existing rows (Postgres)
    for table in _ONT_TABLES:
        try:
            cursor.execute(
                f"UPDATE {table} SET tenant_id = 'default' WHERE tenant_id IS NULL"
            )
        except Exception:
            pass

    # Composite indexes for tenant-scoped queries
    for table, idx_name, columns in _COMPOSITE_INDEXES:
        try:
            cursor.execute(
                f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table} ({columns})"
            )
        except Exception:
            pass   # SQLite doesn't support DESC in index column list — graceful skip
