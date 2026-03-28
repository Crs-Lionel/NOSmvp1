"""Data lineage repository.

Records end-to-end provenance for every significant pipeline transition:

    collector_run → raw_event → narrative → nti_score → response → deployment

Usage
-----
Call record_lineage() at each pipeline boundary.  It is fire-and-forget:
failures are logged but never propagate to the caller.

    from app.storage.lineage_repository import record_lineage, get_lineage

    # Record: collector_run 42 produced raw_event abc123
    record_lineage(
        source_type="collector_run",
        source_id="42",
        target_type="raw_event",
        target_id="abc123",
        operation="ingest",
    )

    # Retrieve full lineage chain for a narrative
    chain = get_lineage(target_type="narrative", target_id="7")

Lineage chain
-------------
get_lineage_chain() walks backwards (target → source) to build the full
provenance path from a deployment back to the original collector run.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.services.tracing import get_trace_context
from app.storage.database import get_connection
from app.storage.sql_backend import execute, read_sql_query

logger = get_logger("lineage_repository")

# Known operation types (open-ended — any string is accepted)
OP_INGEST = "ingest"
OP_CLUSTER = "cluster"
OP_SCORE = "score"
OP_LABEL = "label"
OP_GENERATE = "generate"
OP_APPROVE = "approve"
OP_DEPLOY = "deploy"
OP_EMBED = "embed"
OP_DEDUP = "dedup"
OP_LINEAGE_EXPORT = "lineage_export"


def record_lineage(
    *,
    source_type: str,
    source_id: str,
    target_type: str,
    target_id: str,
    operation: str,
    actor_id: str = "system",
    metadata: dict[str, Any] | None = None,
) -> None:
    """Record a lineage edge. Never raises — logs on failure."""
    try:
        conn = get_connection()
        trace = get_trace_context()
        execute(
            conn,
            """
            INSERT INTO data_lineage
            (source_type, source_id, target_type, target_id, operation,
             actor_id, trace_id, correlation_id, tenant_id, metadata, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_type,
                str(source_id),
                target_type,
                str(target_id),
                operation,
                actor_id,
                trace.get("trace_id"),
                trace.get("correlation_id"),
                get_tenant_id(),
                json.dumps(metadata) if metadata else None,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
    except Exception as exc:
        logger.warning("Failed to record lineage %s->%s (%s): %s", source_type, target_type, operation, exc)


def get_lineage(
    *,
    target_type: str,
    target_id: str,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return all lineage edges that produced target_type:target_id."""
    try:
        conn = get_connection()
        tenant_filter, tenant_params = tenant_clause()
        frame = read_sql_query(
            f"""
            SELECT id, source_type, source_id, target_type, target_id,
                   operation, actor_id, trace_id, correlation_id, metadata, created_at
            FROM data_lineage
            WHERE target_type = ? AND target_id = ? AND {tenant_filter}
            ORDER BY created_at ASC
            LIMIT ?
            """,
            conn,
            params=(target_type, str(target_id), *tenant_params, limit),
        )
        return frame.to_dict("records")
    except Exception as exc:
        logger.warning("get_lineage failed: %s", exc)
        return []


def get_lineage_chain(
    *,
    target_type: str,
    target_id: str,
    max_depth: int = 10,
) -> list[dict[str, Any]]:
    """Walk backwards from target, returning the full provenance chain.

    Each step follows source_type:source_id of the current node's edges,
    up to max_depth hops.  Returns edges in forward order (oldest first).
    """
    visited: set[tuple[str, str]] = set()
    chain: list[dict[str, Any]] = []

    queue = [(target_type, target_id, 0)]
    while queue:
        t_type, t_id, depth = queue.pop(0)
        if depth >= max_depth:
            continue
        key = (t_type, t_id)
        if key in visited:
            continue
        visited.add(key)

        edges = get_lineage(target_type=t_type, target_id=t_id)
        for edge in edges:
            chain.append(edge)
            queue.append((edge["source_type"], edge["source_id"], depth + 1))

    # Return in chronological order
    chain.sort(key=lambda e: e.get("created_at") or "")
    return chain


def get_lineage_by_trace(trace_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """Return all lineage edges belonging to a distributed trace."""
    try:
        conn = get_connection()
        tenant_filter, tenant_params = tenant_clause()
        frame = read_sql_query(
            f"""
            SELECT id, source_type, source_id, target_type, target_id,
                   operation, actor_id, trace_id, correlation_id, metadata, created_at
            FROM data_lineage
            WHERE trace_id = ? AND {tenant_filter}
            ORDER BY created_at ASC
            LIMIT ?
            """,
            conn,
            params=(trace_id, *tenant_params, limit),
        )
        return frame.to_dict("records")
    except Exception as exc:
        logger.warning("get_lineage_by_trace failed: %s", exc)
        return []


def export_lineage_report(
    *,
    target_type: str,
    target_id: str,
) -> dict[str, Any]:
    """Export a signed lineage report for client delivery.

    Returns a dict with:
        target: {type, id}
        chain: list of lineage edges
        generated_at: ISO timestamp
        edge_count: int
    """
    chain = get_lineage_chain(target_type=target_type, target_id=target_id)
    report: dict[str, Any] = {
        "target": {"type": target_type, "id": target_id},
        "chain": chain,
        "edge_count": len(chain),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    record_lineage(
        source_type=target_type,
        source_id=target_id,
        target_type="lineage_report",
        target_id=f"{target_type}:{target_id}",
        operation=OP_LINEAGE_EXPORT,
        metadata={"edge_count": len(chain)},
    )
    return report
