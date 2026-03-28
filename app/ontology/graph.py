"""Ontology graph query layer — traversal, ego graphs, temporal queries, and export.

All queries go through this module. Callers (API, dashboard) never touch
ont_* tables directly — they use these typed, validated functions.

Graph concepts:
  - Ego graph: all nodes and edges within N hops of a given actor
  - Neighbor lookup: direct connections of any object
  - Full export: all nodes + edges for visualization (capped at MAX_EXPORT_NODES)
  - Temporal queries: time-windowed traversal, relationship timelines, growth curves
  - Semantic queries: narrative platforms, actor influence networks
  - Phase 4: get_narrative_emotions, get_location_narratives
  - Phase 5: get_narrative_actions, get_action_effectiveness
  - Phase 6: get_emerging_narratives (delegated to semantic_query)
  - Phase 7: get_event_narratives, get_narrative_triggers
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.logger import get_logger

logger = get_logger("ontology_graph")

MAX_EXPORT_NODES = 500   # cap for full-graph export to avoid browser OOM
MAX_EGO_HOPS = 2         # max depth for ego graph traversal


# ── Relationship queries ───────────────────────────────────────────────────────

def get_relationships(
    cursor,
    object_id: str,
    direction: str = "both",
    rel_types: Optional[List[str]] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Return all relationships for a given object ID.

    Args:
        object_id:  Actor or narrative ID.
        direction:  "out" (from_id=object_id), "in" (to_id=object_id), or "both".
        rel_types:  Filter to specific relationship types (e.g. ["AMPLIFIES", "CO_OCCURS"]).
        limit:      Max results.

    Returns:
        List of relationship dicts with full metadata.
    """
    try:
        where_parts = []
        params: List[Any] = []

        if direction == "out":
            where_parts.append("from_id = %s")
            params.append(object_id)
        elif direction == "in":
            where_parts.append("to_id = %s")
            params.append(object_id)
        else:
            where_parts.append("(from_id = %s OR to_id = %s)")
            params.extend([object_id, object_id])

        if rel_types:
            placeholders = ", ".join(["%s"] * len(rel_types))
            where_parts.append(f"rel_type IN ({placeholders})")
            params.extend(rel_types)

        where = " AND ".join(where_parts)
        params.append(limit)

        cursor.execute(
            f"""
            SELECT id, from_id, from_type, to_id, to_type,
                   rel_type, strength, source, evidence, observed_at
            FROM ont_relationships
            WHERE {where}
            ORDER BY strength DESC, observed_at DESC
            LIMIT %s
            """,
            params,
        )
        rows = cursor.fetchall()
        return [
            {
                "id": r[0],
                "from_id": r[1],
                "from_type": r[2],
                "to_id": r[3],
                "to_type": r[4],
                "rel_type": r[5],
                "strength": r[6],
                "source": r[7],
                "evidence": r[8] or {},
                "observed_at": r[9].isoformat() if r[9] else None,
            }
            for r in rows
        ]
    except Exception:
        logger.exception("get_relationships failed for %s", object_id)
        return []


# ── Ego graph ──────────────────────────────────────────────────────────────────

def get_ego_graph(
    cursor,
    root_id: str,
    hops: int = 1,
    rel_types: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Return all nodes and edges within N hops of root_id.

    Args:
        root_id:   Starting actor or narrative ID.
        hops:      Traversal depth (1 = direct neighbors, 2 = neighbors-of-neighbors).
        rel_types: Optional filter on relationship types.

    Returns:
        {nodes: [...], edges: [...], root_id, hop_count}
    """
    hops = min(hops, MAX_EGO_HOPS)
    visited_nodes: Dict[str, Dict] = {}
    visited_edges: List[Dict] = []
    edge_ids_seen: set = set()

    frontier = {root_id}

    for _ in range(hops):
        next_frontier: set = set()
        for node_id in frontier:
            if node_id in visited_nodes:
                continue

            # Load actor or narrative object
            obj = _load_object(cursor, node_id)
            if obj:
                visited_nodes[node_id] = obj

            # Load its relationships
            rels = get_relationships(cursor, node_id, direction="both",
                                     rel_types=rel_types, limit=50)
            for rel in rels:
                edge_key = (rel["from_id"], rel["to_id"], rel["rel_type"])
                if edge_key not in edge_ids_seen:
                    edge_ids_seen.add(edge_key)
                    visited_edges.append(rel)

                neighbor = rel["to_id"] if rel["from_id"] == node_id else rel["from_id"]
                if neighbor not in visited_nodes:
                    next_frontier.add(neighbor)

        frontier = next_frontier

    # Load any unvisited neighbor nodes
    for node_id in frontier:
        if node_id not in visited_nodes:
            obj = _load_object(cursor, node_id)
            if obj:
                visited_nodes[node_id] = obj

    return {
        "root_id": root_id,
        "hop_count": hops,
        "nodes": list(visited_nodes.values()),
        "edges": visited_edges,
        "node_count": len(visited_nodes),
        "edge_count": len(visited_edges),
    }


def _load_object(cursor, object_id: str) -> Optional[Dict[str, Any]]:
    """Load an actor or narrative by ID — tries actors first, then narratives."""
    try:
        cursor.execute(
            "SELECT id, canonical, actor_type, risk_score, appearance_count, last_seen "
            "FROM ont_actors WHERE id = %s",
            (object_id,),
        )
        row = cursor.fetchone()
        if row:
            return {
                "id": row[0],
                "label": row[1],
                "object_type": "ACTOR",
                "actor_type": row[2],
                "risk_score": row[3],
                "appearance_count": row[4],
                "last_seen": row[5].isoformat() if row[5] else None,
            }
    except Exception:
        pass

    try:
        cursor.execute(
            "SELECT id, label, risk_level, nti_score, post_count, last_seen "
            "FROM ont_narratives WHERE id = %s",
            (object_id,),
        )
        row = cursor.fetchone()
        if row:
            return {
                "id": row[0],
                "label": row[1] or "(unlabelled)",
                "object_type": "NARRATIVE",
                "risk_level": row[2],
                "nti_score": row[3],
                "post_count": row[4],
                "last_seen": row[5].isoformat() if row[5] else None,
            }
    except Exception:
        pass

    return None


# ── Full graph export ──────────────────────────────────────────────────────────

def export_full_graph(cursor, limit_nodes: int = MAX_EXPORT_NODES) -> Dict[str, Any]:
    """Export the full ontology graph (capped at limit_nodes).

    Returns nodes + edges in a format compatible with Plotly/NetworkX/D3.
    Nodes are ordered by risk_score (actors) or nti_score (narratives) descending.
    """
    nodes: List[Dict] = []
    edges: List[Dict] = []

    try:
        # Top actors by risk
        cursor.execute(
            """
            SELECT id, canonical, actor_type, risk_score, appearance_count, last_seen
            FROM ont_actors
            ORDER BY risk_score DESC, appearance_count DESC
            LIMIT %s
            """,
            (limit_nodes // 2,),
        )
        for r in cursor.fetchall():
            nodes.append({
                "id": r[0],
                "label": r[1],
                "object_type": "ACTOR",
                "actor_type": r[2],
                "risk_score": r[3],
                "appearance_count": r[4],
                "last_seen": r[5].isoformat() if r[5] else None,
            })

        # Top narratives by NTI
        cursor.execute(
            """
            SELECT id, label, risk_level, nti_score, post_count, last_seen
            FROM ont_narratives
            ORDER BY nti_score DESC NULLS LAST, post_count DESC
            LIMIT %s
            """,
            (limit_nodes // 2,),
        )
        for r in cursor.fetchall():
            nodes.append({
                "id": r[0],
                "label": r[1] or "(unlabelled)",
                "object_type": "NARRATIVE",
                "risk_level": r[2],
                "nti_score": r[3],
                "post_count": r[4],
                "last_seen": r[5].isoformat() if r[5] else None,
            })

        node_ids = {n["id"] for n in nodes}

        # Edges between included nodes only
        cursor.execute(
            """
            SELECT from_id, from_type, to_id, to_type, rel_type, strength, source
            FROM ont_relationships
            WHERE from_id = ANY(%s) AND to_id = ANY(%s)
            ORDER BY strength DESC
            LIMIT 2000
            """,
            (list(node_ids), list(node_ids)),
        )
        for r in cursor.fetchall():
            edges.append({
                "from_id": r[0],
                "from_type": r[1],
                "to_id": r[2],
                "to_type": r[3],
                "rel_type": r[4],
                "strength": r[5],
                "source": r[6],
            })

    except Exception:
        logger.exception("export_full_graph failed")

    return {
        "nodes": nodes,
        "edges": edges,
        "node_count": len(nodes),
        "edge_count": len(edges),
    }


# ── Stats ──────────────────────────────────────────────────────────────────────

def get_graph_stats(cursor, tenant_id: str = "default") -> Dict[str, Any]:
    """Return high-level ontology graph statistics."""
    stats: Dict[str, Any] = {}

    def _count(table: str) -> int:
        for q in [
            f"SELECT COUNT(*) FROM {table} WHERE tenant_id = %s",
            f"SELECT COUNT(*) FROM {table}",
        ]:
            try:
                cursor.execute(q, (tenant_id,)) if "%s" in q else cursor.execute(q)
                row = cursor.fetchone()
                return row[0] if row else 0
            except Exception:
                pass
        return 0

    try:
        stats["total_actors"]        = _count("ont_actors")
        stats["total_narratives"]    = _count("ont_narratives")
        stats["total_relationships"] = _count("ont_relationships")
        stats["total_campaigns"]     = _count("ont_campaigns")
        stats["total_platforms"]     = _count("ont_platforms")
        stats["total_content"]       = _count("ont_content")
        stats["total_locations"]     = _count("ont_locations")
        stats["total_psych_vectors"] = _count("ont_psych_vectors")
        stats["total_events"]        = _count("ont_events")
        stats["total_actions"]       = _count("ont_actions")

        cursor.execute(
            "SELECT rel_type, COUNT(*) FROM ont_relationships GROUP BY rel_type ORDER BY COUNT(*) DESC"
        )
        stats["relationships_by_type"] = {r[0]: r[1] for r in (cursor.fetchall() or [])}

        cursor.execute(
            "SELECT actor_type, COUNT(*) FROM ont_actors GROUP BY actor_type ORDER BY COUNT(*) DESC"
        )
        stats["actors_by_type"] = {r[0]: r[1] for r in (cursor.fetchall() or [])}

        cursor.execute(
            "SELECT id, canonical, risk_score FROM ont_actors ORDER BY risk_score DESC LIMIT 5"
        )
        stats["top_risk_actors"] = [
            {"id": r[0], "canonical": r[1], "risk_score": r[2]}
            for r in (cursor.fetchall() or [])
        ]

    except Exception:
        logger.exception("get_graph_stats failed")

    return stats


# ── Phase 2: Semantic query functions ─────────────────────────────────────────

def get_narrative_platforms(
    cursor,
    narrative_id: str,
) -> List[Dict[str, Any]]:
    """Return all platforms carrying a narrative via SPREADS_ON edges.

    Returns platform objects ordered by risk_weight descending.
    """
    try:
        cursor.execute(
            """
            SELECT p.id, p.name, p.platform_type, p.risk_weight,
                   p.narrative_count, p.post_count, r.strength, r.observed_at
            FROM ont_relationships r
            JOIN ont_platforms p ON p.id = r.to_id
            WHERE r.from_id = %s
              AND r.rel_type = 'SPREADS_ON'
              AND r.to_type  = 'PLATFORM'
            ORDER BY p.risk_weight DESC, r.strength DESC
            """,
            (narrative_id,),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "platform_id":    r[0],
                "name":           r[1],
                "platform_type":  r[2],
                "risk_weight":    r[3],
                "narrative_count": r[4],
                "post_count":     r[5],
                "spread_strength": r[6],
                "first_observed": r[7].isoformat() if r[7] else None,
            }
            for r in rows
        ]
    except Exception:
        logger.exception("get_narrative_platforms failed for %s", narrative_id)
        return []


def get_actor_influence_network(
    cursor,
    actor_id: str,
    direction: str = "both",
    limit: int = 50,
) -> Dict[str, Any]:
    """Return the directional INFLUENCES network for an actor.

    Args:
        actor_id:  The actor to query.
        direction: "out" = actors this actor influences,
                   "in"  = actors that influence this actor,
                   "both" = full influence neighbourhood.
        limit:     Max edges to return.

    Returns:
        {influencing: [...], influenced_by: [...], influence_score}
    """
    influencing: List[Dict] = []
    influenced_by: List[Dict] = []

    try:
        if direction in ("out", "both"):
            cursor.execute(
                """
                SELECT r.to_id, a.canonical, a.actor_type, a.risk_score,
                       r.strength, r.evidence
                FROM ont_relationships r
                LEFT JOIN ont_actors a ON a.id = r.to_id
                WHERE r.from_id  = %s
                  AND r.rel_type = 'INFLUENCES'
                  AND r.from_type = 'ACTOR'
                ORDER BY r.strength DESC
                LIMIT %s
                """,
                (actor_id, limit),
            )
            for row in (cursor.fetchall() or []):
                influencing.append({
                    "actor_id":    row[0],
                    "canonical":   row[1],
                    "actor_type":  row[2],
                    "risk_score":  row[3],
                    "strength":    row[4],
                    "evidence":    row[5] or {},
                })

        if direction in ("in", "both"):
            cursor.execute(
                """
                SELECT r.from_id, a.canonical, a.actor_type, a.risk_score,
                       r.strength, r.evidence
                FROM ont_relationships r
                LEFT JOIN ont_actors a ON a.id = r.from_id
                WHERE r.to_id    = %s
                  AND r.rel_type = 'INFLUENCES'
                  AND r.to_type  = 'ACTOR'
                ORDER BY r.strength DESC
                LIMIT %s
                """,
                (actor_id, limit),
            )
            for row in (cursor.fetchall() or []):
                influenced_by.append({
                    "actor_id":    row[0],
                    "canonical":   row[1],
                    "actor_type":  row[2],
                    "risk_score":  row[3],
                    "strength":    row[4],
                    "evidence":    row[5] or {},
                })

    except Exception:
        logger.exception("get_actor_influence_network failed for %s", actor_id)

    # Composite influence score: average of outbound strengths
    out_strengths = [e["strength"] for e in influencing if e.get("strength")]
    influence_score = sum(out_strengths) / len(out_strengths) if out_strengths else 0.0

    return {
        "actor_id":        actor_id,
        "influencing":     influencing,
        "influenced_by":   influenced_by,
        "influence_score": round(influence_score, 4),
    }


def get_campaign_graph(cursor, campaign_id: str) -> Dict[str, Any]:
    """Return the full sub-graph for a campaign.

    Includes: the campaign node, all narratives BELONGS_TO it,
    all actors in those narratives, and all platforms via SPREADS_ON.
    """
    result: Dict[str, Any] = {
        "campaign_id": campaign_id,
        "campaign":    None,
        "narratives":  [],
        "actors":      [],
        "platforms":   [],
        "edges":       [],
    }

    try:
        cursor.execute(
            "SELECT id, name, threat_level, severity_score, narrative_count, status, first_seen, last_seen FROM ont_campaigns WHERE id = %s",
            (campaign_id,),
        )
        row = cursor.fetchone()
        if row:
            result["campaign"] = {
                "id": row[0], "name": row[1], "threat_level": row[2],
                "severity_score": row[3], "narrative_count": row[4],
                "status": row[5],
                "first_seen": row[6].isoformat() if row[6] else None,
                "last_seen":  row[7].isoformat() if row[7] else None,
            }
    except Exception:
        pass

    try:
        cursor.execute(
            """
            SELECT n.id, n.label, n.risk_level, n.nti_score, n.post_count, n.last_seen
            FROM ont_narratives n
            JOIN ont_relationships r ON r.from_id = n.id
            WHERE r.to_id = %s AND r.rel_type = 'BELONGS_TO' AND r.to_type = 'CAMPAIGN'
            ORDER BY n.nti_score DESC NULLS LAST
            """,
            (campaign_id,),
        )
        for row in (cursor.fetchall() or []):
            result["narratives"].append({
                "id": row[0], "label": row[1] or "(unlabelled)",
                "risk_level": row[2], "nti_score": row[3],
                "post_count": row[4],
                "last_seen":  row[5].isoformat() if row[5] else None,
            })
            result["edges"].append({
                "from_id": row[0], "to_id": campaign_id,
                "rel_type": "BELONGS_TO",
            })
    except Exception:
        logger.exception("get_campaign_graph narrative load failed for %s", campaign_id)

    # Collect actors from campaign's actor_ids JSON
    try:
        cursor.execute("SELECT actor_ids FROM ont_campaigns WHERE id = %s", (campaign_id,))
        row = cursor.fetchone()
        if row:
            actor_ids = row[0] if isinstance(row[0], list) else json.loads(row[0] or "[]")
            if actor_ids:
                placeholders = ",".join(["%s"] * len(actor_ids))
                cursor.execute(
                    f"SELECT id, canonical, actor_type, risk_score FROM ont_actors WHERE id IN ({placeholders})",
                    actor_ids,
                )
                for r in (cursor.fetchall() or []):
                    result["actors"].append({
                        "id": r[0], "canonical": r[1],
                        "actor_type": r[2], "risk_score": r[3],
                    })
    except Exception:
        logger.exception("get_campaign_graph actor load failed for %s", campaign_id)

    return result


# ── Phase 3: Temporal query layer ─────────────────────────────────────────────

def get_ego_graph_at(
    cursor,
    root_id: str,
    before: Optional[str] = None,
    after: Optional[str] = None,
    hops: int = 1,
    rel_types: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Time-windowed ego graph — only edges observed within the given window.

    Args:
        root_id:  Starting node ID.
        before:   ISO-8601 datetime string — only edges observed before this.
        after:    ISO-8601 datetime string — only edges observed after this.
        hops:     Traversal depth.
        rel_types: Optional filter on relationship types.

    Returns same structure as get_ego_graph() but temporally filtered.
    """
    hops = min(hops, MAX_EGO_HOPS)
    visited_nodes: Dict[str, Dict] = {}
    visited_edges: List[Dict] = []
    edge_ids_seen: set = set()

    frontier = {root_id}

    for _ in range(hops):
        next_frontier: set = set()
        for node_id in frontier:
            if node_id in visited_nodes:
                continue

            obj = _load_object(cursor, node_id)
            if obj:
                visited_nodes[node_id] = obj

            rels = _get_relationships_windowed(
                cursor, node_id,
                direction="both",
                rel_types=rel_types,
                before=before,
                after=after,
                limit=50,
            )
            for rel in rels:
                edge_key = (rel["from_id"], rel["to_id"], rel["rel_type"])
                if edge_key not in edge_ids_seen:
                    edge_ids_seen.add(edge_key)
                    visited_edges.append(rel)

                neighbor = rel["to_id"] if rel["from_id"] == node_id else rel["from_id"]
                if neighbor not in visited_nodes:
                    next_frontier.add(neighbor)

        frontier = next_frontier

    for node_id in frontier:
        if node_id not in visited_nodes:
            obj = _load_object(cursor, node_id)
            if obj:
                visited_nodes[node_id] = obj

    return {
        "root_id":     root_id,
        "hop_count":   hops,
        "time_window": {"after": after, "before": before},
        "nodes":       list(visited_nodes.values()),
        "edges":       visited_edges,
        "node_count":  len(visited_nodes),
        "edge_count":  len(visited_edges),
    }


def _get_relationships_windowed(
    cursor,
    object_id: str,
    direction: str = "both",
    rel_types: Optional[List[str]] = None,
    before: Optional[str] = None,
    after: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Internal: get_relationships with optional time window on observed_at."""
    try:
        where_parts = []
        params: List[Any] = []

        if direction == "out":
            where_parts.append("from_id = %s")
            params.append(object_id)
        elif direction == "in":
            where_parts.append("to_id = %s")
            params.append(object_id)
        else:
            where_parts.append("(from_id = %s OR to_id = %s)")
            params.extend([object_id, object_id])

        if rel_types:
            placeholders = ", ".join(["%s"] * len(rel_types))
            where_parts.append(f"rel_type IN ({placeholders})")
            params.extend(rel_types)

        if after:
            where_parts.append("observed_at >= %s")
            params.append(after)

        if before:
            where_parts.append("observed_at <= %s")
            params.append(before)

        where = " AND ".join(where_parts)
        params.append(limit)

        cursor.execute(
            f"""
            SELECT id, from_id, from_type, to_id, to_type,
                   rel_type, strength, source, evidence, observed_at
            FROM ont_relationships
            WHERE {where}
            ORDER BY strength DESC, observed_at DESC
            LIMIT %s
            """,
            params,
        )
        rows = cursor.fetchall() or []
        return [
            {
                "id": r[0], "from_id": r[1], "from_type": r[2],
                "to_id": r[3], "to_type": r[4], "rel_type": r[5],
                "strength": r[6], "source": r[7],
                "evidence": r[8] or {},
                "observed_at": r[9].isoformat() if r[9] else None,
            }
            for r in rows
        ]
    except Exception:
        logger.exception("_get_relationships_windowed failed for %s", object_id)
        return []


def get_relationship_timeline(
    cursor,
    from_id: str,
    to_id: str,
    rel_type: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Return the historical record of a relationship between two objects.

    Shows how the strength of the connection evolved over time.
    Each row is one observation (one pipeline run that detected the relationship).

    Args:
        from_id:   Source object ID.
        to_id:     Target object ID.
        rel_type:  Optional filter (e.g. "AMPLIFIES"). All types if None.
        limit:     Max records to return (most recent first).

    Returns:
        List of {rel_type, strength, source, evidence, observed_at} dicts.
    """
    try:
        where_parts = ["from_id = %s", "to_id = %s"]
        params: List[Any] = [from_id, to_id]

        if rel_type:
            where_parts.append("rel_type = %s")
            params.append(rel_type)

        params.append(limit)
        cursor.execute(
            f"""
            SELECT rel_type, strength, source, evidence, observed_at, updated_at
            FROM ont_relationships
            WHERE {" AND ".join(where_parts)}
            ORDER BY observed_at DESC
            LIMIT %s
            """,
            params,
        )
        rows = cursor.fetchall() or []
        return [
            {
                "rel_type":    r[0],
                "strength":    r[1],
                "source":      r[2],
                "evidence":    r[3] or {},
                "observed_at": r[4].isoformat() if r[4] else None,
                "updated_at":  r[5].isoformat() if r[5] else None,
            }
            for r in rows
        ]
    except Exception:
        logger.exception(
            "get_relationship_timeline failed for %s → %s", from_id, to_id
        )
        return []


def get_narrative_growth_curve(
    cursor,
    narrative_id: str,
    bucket: str = "day",
) -> List[Dict[str, Any]]:
    """Return a time-series growth curve for a narrative.

    Plots how many actors, platforms, and relationships were first observed
    at each time bucket (day/hour/week). Uses observed_at on relationships
    as the event timestamp.

    Args:
        narrative_id: Narrative to query.
        bucket:       Time bucket — "hour", "day" (default), "week".

    Returns:
        List of {period, actor_count, platform_count, relationship_count}
        ordered chronologically.
    """
    # Map bucket to SQL truncation
    _trunc = {"hour": "hour", "day": "day", "week": "week"}.get(bucket, "day")

    try:
        cursor.execute(
            f"""
            SELECT
                DATE_TRUNC(%s, observed_at)::date   AS period,
                SUM(CASE WHEN from_type = 'ACTOR'    THEN 1 ELSE 0 END) AS actor_events,
                SUM(CASE WHEN rel_type  = 'SPREADS_ON' THEN 1 ELSE 0 END) AS platform_events,
                COUNT(*)                              AS total_events
            FROM ont_relationships
            WHERE (from_id = %s OR to_id = %s)
              AND observed_at IS NOT NULL
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            (_trunc, narrative_id, narrative_id),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "period":             str(r[0]),
                "actor_events":       r[1],
                "platform_events":    r[2],
                "total_events":       r[3],
            }
            for r in rows
        ]
    except Exception:
        # SQLite fallback — DATE_TRUNC not available; use strftime
        try:
            _fmt = {"hour": "%Y-%m-%dT%H", "day": "%Y-%m-%d", "week": "%Y-W%W"}.get(bucket, "%Y-%m-%d")
            cursor.execute(
                f"""
                SELECT
                    strftime('{_fmt}', observed_at)        AS period,
                    SUM(CASE WHEN from_type = 'ACTOR'      THEN 1 ELSE 0 END),
                    SUM(CASE WHEN rel_type = 'SPREADS_ON'  THEN 1 ELSE 0 END),
                    COUNT(*)
                FROM ont_relationships
                WHERE (from_id = ? OR to_id = ?)
                  AND observed_at IS NOT NULL
                GROUP BY 1
                ORDER BY 1 ASC
                """,
                (narrative_id, narrative_id),
            )
            rows = cursor.fetchall() or []
            return [
                {
                    "period":          r[0],
                    "actor_events":    r[1],
                    "platform_events": r[2],
                    "total_events":    r[3],
                }
                for r in rows
            ]
        except Exception:
            logger.exception(
                "get_narrative_growth_curve failed for %s", narrative_id
            )
            return []


def get_actor_activity_timeline(
    cursor,
    actor_id: str,
    limit: int = 90,
) -> List[Dict[str, Any]]:
    """Return a per-day activity timeline for an actor.

    Shows how many narratives the actor was linked to each day,
    derived from the observed_at on AMPLIFIES and ORIGINATES edges.

    Args:
        actor_id:  Actor to query.
        limit:     Max day-buckets to return (most recent first).

    Returns:
        List of {date, narrative_count, avg_nti, rel_types} ordered desc.
    """
    try:
        cursor.execute(
            """
            SELECT
                DATE_TRUNC('day', r.observed_at)::date AS day,
                COUNT(DISTINCT r.to_id)                AS narrative_count,
                AVG(n.nti_score)                       AS avg_nti,
                array_agg(DISTINCT r.rel_type)         AS rel_types
            FROM ont_relationships r
            LEFT JOIN ont_narratives n ON n.id = r.to_id
            WHERE r.from_id   = %s
              AND r.from_type = 'ACTOR'
              AND r.rel_type  IN ('AMPLIFIES', 'ORIGINATES')
              AND r.observed_at IS NOT NULL
            GROUP BY 1
            ORDER BY 1 DESC
            LIMIT %s
            """,
            (actor_id, limit),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "date":             str(r[0]),
                "narrative_count":  r[1],
                "avg_nti":          round(float(r[2]), 2) if r[2] else None,
                "rel_types":        r[3] if isinstance(r[3], list) else [r[3]],
            }
            for r in rows
        ]
    except Exception:
        # SQLite fallback
        try:
            cursor.execute(
                """
                SELECT
                    strftime('%Y-%m-%d', r.observed_at) AS day,
                    COUNT(DISTINCT r.to_id),
                    AVG(n.nti_score),
                    GROUP_CONCAT(DISTINCT r.rel_type)
                FROM ont_relationships r
                LEFT JOIN ont_narratives n ON n.id = r.to_id
                WHERE r.from_id   = ?
                  AND r.from_type = 'ACTOR'
                  AND r.rel_type  IN ('AMPLIFIES', 'ORIGINATES')
                  AND r.observed_at IS NOT NULL
                GROUP BY 1
                ORDER BY 1 DESC
                LIMIT ?
                """,
                (actor_id, limit),
            )
            rows = cursor.fetchall() or []
            return [
                {
                    "date":             r[0],
                    "narrative_count":  r[1],
                    "avg_nti":          round(float(r[2]), 2) if r[2] else None,
                    "rel_types":        r[3].split(",") if r[3] else [],
                }
                for r in rows
            ]
        except Exception:
            logger.exception(
                "get_actor_activity_timeline failed for %s", actor_id
            )
            return []


# ── Phase 4: Location + PsychVector queries ────────────────────────────────────

def get_narrative_emotions(
    cursor,
    narrative_id: str,
) -> List[Dict[str, Any]]:
    """Return all psychological vectors (emotions) a narrative EVOKES.

    Returns list ordered by edge strength descending.
    """
    try:
        cursor.execute(
            """
            SELECT pv.id, pv.vector_type, pv.label, pv.description,
                   pv.narrative_count, r.strength, r.observed_at
            FROM ont_relationships r
            JOIN ont_psych_vectors pv ON pv.id = r.to_id
            WHERE r.from_id  = %s
              AND r.rel_type = 'EVOKES'
              AND r.to_type  = 'PSYCH_VECTOR'
            ORDER BY r.strength DESC
            """,
            (narrative_id,),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "vector_id":       r[0],
                "vector_type":     r[1],
                "label":           r[2],
                "description":     r[3],
                "narrative_count": r[4],
                "strength":        r[5],
                "first_observed":  r[6].isoformat() if r[6] else None,
            }
            for r in rows
        ]
    except Exception:
        logger.exception("get_narrative_emotions failed for %s", narrative_id)
        return []


def get_location_narratives(
    cursor,
    location_name: str,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Return all narratives OBSERVED_IN a given location.

    Args:
        location_name: Location name or country code to query.
        limit:         Max results.

    Returns narratives ordered by NTI score descending.
    """
    import hashlib as _hashlib
    loc_id = _hashlib.md5(location_name.lower().strip().encode()).hexdigest()

    try:
        cursor.execute(
            """
            SELECT n.id, n.label, n.risk_level, n.nti_score, n.post_count,
                   n.last_seen, r.strength
            FROM ont_relationships r
            JOIN ont_narratives n ON n.id = r.from_id
            WHERE r.to_id    = %s
              AND r.rel_type = 'OBSERVED_IN'
              AND r.from_type = 'NARRATIVE'
            ORDER BY n.nti_score DESC NULLS LAST, r.strength DESC
            LIMIT %s
            """,
            (loc_id, limit),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "id":          r[0],
                "label":       r[1] or "(unlabelled)",
                "risk_level":  r[2],
                "nti_score":   r[3],
                "post_count":  r[4],
                "last_seen":   r[5].isoformat() if r[5] else None,
                "strength":    r[6],
            }
            for r in rows
        ]
    except Exception:
        logger.exception("get_location_narratives failed for %s", location_name)
        return []


# ── Phase 5: Action layer queries ──────────────────────────────────────────────

def get_narrative_actions(
    cursor,
    narrative_id: str,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Return all Action objects deployed against a narrative.

    Includes effectiveness metrics (nti_delta) where available.
    """
    try:
        cursor.execute(
            """
            SELECT id, action_type, channel, content_format, status,
                   outcome, nti_at_action, nti_72h_post, nti_delta,
                   post_url, reach_estimate, deployed_at
            FROM ont_actions
            WHERE narrative_id = %s
            ORDER BY deployed_at DESC NULLS LAST
            LIMIT %s
            """,
            (narrative_id, limit),
        )
    except Exception:
        try:
            cursor.execute(
                """
                SELECT id, action_type, channel, content_format, status,
                       outcome, nti_at_action, nti_72h_post, nti_delta,
                       post_url, reach_estimate, deployed_at
                FROM ont_actions
                WHERE narrative_id = ?
                ORDER BY deployed_at DESC
                LIMIT ?
                """,
                (narrative_id, limit),
            )
        except Exception:
            logger.exception("get_narrative_actions failed for %s", narrative_id)
            return []

    rows = cursor.fetchall() or []
    return [
        {
            "id":             r[0],
            "action_type":    r[1],
            "channel":        r[2],
            "content_format": r[3],
            "status":         r[4],
            "outcome":        r[5],
            "nti_at_action":  r[6],
            "nti_72h_post":   r[7],
            "nti_delta":      r[8],
            "post_url":       r[9],
            "reach_estimate": r[10],
            "deployed_at":    r[11].isoformat() if r[11] else None,
        }
        for r in rows
    ]


def get_action_effectiveness(
    cursor,
    days: int = 30,
    tenant_id: str = "default",
) -> Dict[str, Any]:
    """Return effectiveness statistics across all actions in the last N days.

    Returns:
        {total, effective, ineffective, unknown, effectiveness_rate,
         avg_nti_delta, by_channel: {...}, by_action_type: {...}}
    """
    try:
        cursor.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN outcome = 'EFFECTIVE'   THEN 1 ELSE 0 END) AS effective,
                SUM(CASE WHEN outcome = 'INEFFECTIVE' THEN 1 ELSE 0 END) AS ineffective,
                SUM(CASE WHEN outcome = 'UNKNOWN'     THEN 1 ELSE 0 END) AS unknown,
                AVG(CASE WHEN nti_delta IS NOT NULL    THEN nti_delta END) AS avg_nti_delta
            FROM ont_actions
            WHERE deployed_at >= NOW() - INTERVAL '%s days'
            """,
            (days,),
        )
        row = cursor.fetchone()
    except Exception:
        try:
            cursor.execute(
                """
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN outcome='EFFECTIVE' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN outcome='INEFFECTIVE' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN outcome='UNKNOWN' THEN 1 ELSE 0 END),
                    AVG(nti_delta)
                FROM ont_actions
                WHERE deployed_at >= datetime('now', ? || ' days')
                """,
                (f"-{days}",),
            )
            row = cursor.fetchone()
        except Exception:
            logger.exception("get_action_effectiveness failed")
            return {}

    if not row:
        return {}

    total, effective, ineffective, unknown, avg_delta = (
        row[0] or 0, row[1] or 0, row[2] or 0, row[3] or 0, row[4]
    )
    effectiveness_rate = (effective / total) if total > 0 else 0.0

    # Per-channel breakdown
    by_channel: Dict[str, Dict] = {}
    try:
        cursor.execute(
            """
            SELECT channel,
                   COUNT(*) AS total,
                   SUM(CASE WHEN outcome = 'EFFECTIVE' THEN 1 ELSE 0 END) AS effective,
                   AVG(nti_delta) AS avg_delta
            FROM ont_actions
            WHERE deployed_at >= NOW() - INTERVAL '%s days'
              AND channel IS NOT NULL
            GROUP BY channel
            ORDER BY total DESC
            """,
            (days,),
        )
        for r in (cursor.fetchall() or []):
            by_channel[r[0]] = {
                "total": r[1], "effective": r[2],
                "effectiveness_rate": (r[2] / r[1]) if r[1] else 0.0,
                "avg_nti_delta": round(float(r[3]), 2) if r[3] else None,
            }
    except Exception:
        pass

    return {
        "total":              total,
        "effective":          effective,
        "ineffective":        ineffective,
        "unknown":            unknown,
        "effectiveness_rate": round(effectiveness_rate, 4),
        "avg_nti_delta":      round(float(avg_delta), 2) if avg_delta else None,
        "by_channel":         by_channel,
        "window_days":        days,
    }


# ── Phase 7: Event + TRIGGERS queries ─────────────────────────────────────────

def get_event_narratives(
    cursor,
    event_id: str,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Return all narratives triggered by a given event.

    Includes pre-positioning flag: narratives that appeared BEFORE the event
    are the most dangerous (coordinated pre-positioning).
    """
    try:
        cursor.execute(
            """
            SELECT n.id, n.label, n.risk_level, n.nti_score, n.post_count,
                   n.first_seen, r.strength, r.evidence
            FROM ont_relationships r
            JOIN ont_narratives n ON n.id = r.to_id
            WHERE r.from_id  = %s
              AND r.rel_type = 'TRIGGERS'
              AND r.from_type = 'EVENT'
            ORDER BY n.nti_score DESC NULLS LAST, r.strength DESC
            LIMIT %s
            """,
            (event_id, limit),
        )
        rows = cursor.fetchall() or []
        result = []
        for r in rows:
            evidence = r[7] or {}
            if isinstance(evidence, str):
                try:
                    evidence = json.loads(evidence)
                except Exception:
                    evidence = {}
            result.append({
                "id":             r[0],
                "label":          r[1] or "(unlabelled)",
                "risk_level":     r[2],
                "nti_score":      r[3],
                "post_count":     r[4],
                "first_seen":     r[5].isoformat() if r[5] else None,
                "trigger_strength": r[6],
                "time_delta_hours": evidence.get("time_delta_hours"),
                "pre_positioned": evidence.get("pre_positioned", False),
            })
        return result
    except Exception:
        logger.exception("get_event_narratives failed for %s", event_id)
        return []


def get_narrative_triggers(
    cursor,
    narrative_id: str,
) -> List[Dict[str, Any]]:
    """Return all real-world events that may have triggered a narrative.

    Most useful for answering: "Was this narrative triggered by an election?
    Was it pre-positioned before the event?"
    """
    try:
        cursor.execute(
            """
            SELECT e.id, e.event_type, e.title, e.occurred_at,
                   e.source_url, e.location_id, r.strength, r.evidence
            FROM ont_relationships r
            JOIN ont_events e ON e.id = r.from_id
            WHERE r.to_id    = %s
              AND r.rel_type = 'TRIGGERS'
              AND r.from_type = 'EVENT'
            ORDER BY r.strength DESC
            """,
            (narrative_id,),
        )
        rows = cursor.fetchall() or []
        result = []
        for r in rows:
            evidence = r[7] or {}
            if isinstance(evidence, str):
                try:
                    evidence = json.loads(evidence)
                except Exception:
                    evidence = {}
            result.append({
                "event_id":         r[0],
                "event_type":       r[1],
                "title":            r[2],
                "occurred_at":      r[3].isoformat() if r[3] else None,
                "source_url":       r[4],
                "location_id":      r[5],
                "trigger_strength": r[6],
                "time_delta_hours": evidence.get("time_delta_hours"),
                "pre_positioned":   evidence.get("pre_positioned", False),
            })
        return result
    except Exception:
        logger.exception("get_narrative_triggers failed for %s", narrative_id)
        return []
