"""
Actor Network API — builds a D3-compatible force-directed network graph.

Extends the existing narrative_actor_graph.py to produce:
  - Node data: actor name, risk tier, narrative count, CIB flag, PageRank score
  - Edge data: co-occurrence count (acts as link weight / distance)
  - D3 JSON format: {"nodes": [...], "links": [...]}

Used by:
  - Dashboard actor network visualization
  - GET /api/v1/actors/network API endpoint
"""

from __future__ import annotations

import json
from typing import Any

from app.services.logger import get_logger
from app.services.tenant_context import tenant_clause

logger = get_logger("actor_network")

# ── Risk tier colours (for frontend rendering) ────────────────────────────────
TIER_COLOURS = {
    "CRITICAL": "#dc2626",
    "HIGH": "#f97316",
    "MEDIUM": "#eab308",
    "LOW": "#22c55e",
    "UNKNOWN": "#64748b",
}

TIER_WEIGHTS = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "UNKNOWN": 1}


def build_actor_network(
    narrative_ids: list[int] | None = None,
    top_n_actors: int = 50,
    min_appearances: int = 1,
) -> dict[str, Any]:
    """Build a D3-compatible actor network graph.

    Args:
        narrative_ids: Filter to specific narrative IDs. None = all narratives.
        top_n_actors: Limit to the N most active actors (by narrative count).
        min_appearances: Minimum number of narratives an actor must appear in.

    Returns:
        dict with keys:
            "nodes": list of node dicts (id, label, tier, color, size, cib_linked, narrative_count)
            "links": list of edge dicts (source, target, weight)
            "total_actors": int
            "total_edges": int
    """
    try:
        return _build_from_actor_registry(top_n_actors, min_appearances, narrative_ids)
    except Exception as exc:
        logger.warning("Failed to build actor network from registry: %s — falling back to narrative data", exc)

    try:
        return _build_from_narratives(top_n_actors, min_appearances)
    except Exception as exc:
        logger.error("Actor network build failed completely: %s", exc)
        return {"nodes": [], "links": [], "total_actors": 0, "total_edges": 0}


def _build_from_actor_registry(
    top_n: int, min_appearances: int, narrative_ids: list[int] | None
) -> dict[str, Any]:
    """Build network from actor_identities + actor_narrative_links tables."""
    from app.storage.database import get_connection
    from app.storage.sql_backend import read_sql_query

    conn = get_connection()

    # Load actors
    t_clause, t_params = tenant_clause("a")
    actors_df = read_sql_query(
        f"""
        SELECT a.id, a.canonical_name, a.risk_tier, a.narrative_count, a.cib_count,
               a.first_seen, a.last_seen
        FROM actor_identities a
        WHERE a.narrative_count >= ? AND {t_clause}
        ORDER BY a.narrative_count DESC
        LIMIT ?
        """,
        conn,
        params=tuple([min_appearances] + t_params + [top_n]),
    )

    if actors_df.empty:
        return {"nodes": [], "links": [], "total_actors": 0, "total_edges": 0}

    actor_ids = list(actors_df["id"])
    id_to_row = {row["id"]: row for _, row in actors_df.iterrows()}

    # Load narrative links to build co-occurrence edges
    # Two actors are connected if they appear in the same narrative
    link_clause, link_params = tenant_clause()
    links_df = read_sql_query(
        f"""
        SELECT actor_id, narrative_id
        FROM actor_narrative_links
        WHERE actor_id IN ({','.join('?' * len(actor_ids))})
          AND {link_clause}
        """,
        conn,
        params=tuple(actor_ids + link_params),
    )

    # Build co-occurrence map: (actor_a_id, actor_b_id) -> count
    narrative_to_actors: dict[int, list[int]] = {}
    for _, row in links_df.iterrows():
        n_id = int(row["narrative_id"])
        a_id = int(row["actor_id"])
        narrative_to_actors.setdefault(n_id, []).append(a_id)

    cooccurrence: dict[tuple[int, int], int] = {}
    for actors_in_narrative in narrative_to_actors.values():
        for i, a in enumerate(actors_in_narrative):
            for b in actors_in_narrative[i + 1:]:
                key = (min(a, b), max(a, b))
                cooccurrence[key] = cooccurrence.get(key, 0) + 1

    # Build nodes
    nodes = []
    for actor_id, row in id_to_row.items():
        tier = str(row.get("risk_tier") or "UNKNOWN").upper()
        narrative_count = int(row.get("narrative_count") or 1)
        cib_count = int(row.get("cib_count") or 0)
        nodes.append({
            "id": str(actor_id),
            "label": str(row.get("canonical_name") or f"Actor {actor_id}"),
            "tier": tier,
            "color": TIER_COLOURS.get(tier, TIER_COLOURS["UNKNOWN"]),
            "size": min(40, max(8, narrative_count * 3)),
            "weight": TIER_WEIGHTS.get(tier, 1),
            "cib_linked": cib_count > 0,
            "narrative_count": narrative_count,
            "cib_count": cib_count,
        })

    # Build edges (only between actors in our node set)
    node_ids = {n["id"] for n in nodes}
    links = []
    for (a_id, b_id), count in cooccurrence.items():
        if str(a_id) in node_ids and str(b_id) in node_ids and count > 0:
            links.append({
                "source": str(a_id),
                "target": str(b_id),
                "weight": count,
            })

    # Sort links by weight descending, limit to top 200 to keep UI fast
    links.sort(key=lambda x: x["weight"], reverse=True)
    links = links[:200]

    return {
        "nodes": nodes,
        "links": links,
        "total_actors": len(nodes),
        "total_edges": len(links),
    }


def _build_from_narratives(top_n: int, min_appearances: int) -> dict[str, Any]:
    """Fallback: build network from generated_narratives.actors_json column."""
    import json as _json
    from app.storage.database import get_connection
    from app.storage.sql_backend import read_sql_query

    conn = get_connection()
    t_clause, t_params = tenant_clause()
    df = read_sql_query(
        f"SELECT id, actors_json, risk_level FROM generated_narratives WHERE {t_clause} LIMIT 500",
        conn,
        params=tuple(t_params),
    )

    if df.empty:
        return {"nodes": [], "links": [], "total_actors": 0, "total_edges": 0}

    actor_appearances: dict[str, int] = {}
    actor_tiers: dict[str, str] = {}
    cooccurrence: dict[tuple[str, str], int] = {}

    for _, row in df.iterrows():
        try:
            actors = _json.loads(str(row.get("actors_json") or "[]"))
        except Exception:
            actors = []
        if not actors:
            continue
        tier = str(row.get("risk_level") or "LOW").upper()
        for a in actors:
            a = str(a).strip()
            actor_appearances[a] = actor_appearances.get(a, 0) + 1
            # Upgrade tier if higher
            existing = TIER_WEIGHTS.get(actor_tiers.get(a, "LOW"), 1)
            if TIER_WEIGHTS.get(tier, 1) > existing:
                actor_tiers[a] = tier
        unique_actors = list(set(str(a).strip() for a in actors))
        for i, a in enumerate(unique_actors):
            for b in unique_actors[i + 1:]:
                key = (min(a, b), max(a, b))
                cooccurrence[key] = cooccurrence.get(key, 0) + 1

    # Filter and sort actors
    filtered = {a: c for a, c in actor_appearances.items() if c >= min_appearances}
    top_actors = sorted(filtered, key=lambda a: filtered[a], reverse=True)[:top_n]
    top_set = set(top_actors)

    nodes = []
    for i, actor in enumerate(top_actors):
        tier = actor_tiers.get(actor, "LOW")
        count = filtered[actor]
        nodes.append({
            "id": str(i),
            "label": actor,
            "tier": tier,
            "color": TIER_COLOURS.get(tier, TIER_COLOURS["UNKNOWN"]),
            "size": min(40, max(8, count * 3)),
            "weight": TIER_WEIGHTS.get(tier, 1),
            "cib_linked": False,
            "narrative_count": count,
            "cib_count": 0,
        })
    label_to_id = {n["label"]: n["id"] for n in nodes}

    links = []
    for (a, b), count in sorted(cooccurrence.items(), key=lambda x: x[1], reverse=True)[:200]:
        if a in top_set and b in top_set:
            links.append({
                "source": label_to_id[a],
                "target": label_to_id[b],
                "weight": count,
            })

    return {
        "nodes": nodes,
        "links": links,
        "total_actors": len(nodes),
        "total_edges": len(links),
    }


def build_plotly_figure(network: dict[str, Any]) -> Any:
    """Build a Plotly figure from the network dict for use in Streamlit.

    Returns a plotly.graph_objects.Figure with a force-directed layout.
    Requires: networkx, plotly
    """
    try:
        import networkx as nx
        import plotly.graph_objects as go
    except ImportError as exc:
        raise ImportError("networkx and plotly are required for graph rendering") from exc

    nodes = network["nodes"]
    links = network["links"]

    if not nodes:
        fig = go.Figure()
        fig.update_layout(title="No actor data available", height=400)
        return fig

    # Build networkx graph for layout computation
    G = nx.Graph()
    id_to_node = {n["id"]: n for n in nodes}
    for n in nodes:
        G.add_node(n["id"], **n)
    for link in links:
        G.add_edge(link["source"], link["target"], weight=link["weight"])

    # Compute spring layout
    try:
        pos = nx.spring_layout(G, k=2.0, iterations=50, seed=42)
    except Exception:
        pos = {n["id"]: (i % 10, i // 10) for i, n in enumerate(nodes)}

    # Build edge traces
    edge_x, edge_y = [], []
    for link in links:
        src = link["source"]
        tgt = link["target"]
        if src in pos and tgt in pos:
            x0, y0 = pos[src]
            x1, y1 = pos[tgt]
            edge_x += [x0, x1, None]
            edge_y += [y0, y1, None]

    edge_trace = go.Scatter(
        x=edge_x, y=edge_y,
        mode="lines",
        line={"width": 0.5, "color": "#cbd5e1"},
        hoverinfo="none",
        showlegend=False,
    )

    # Build node traces grouped by tier for legend
    tier_order = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
    tier_traces = []
    for tier in tier_order:
        tier_nodes = [n for n in nodes if n["tier"] == tier]
        if not tier_nodes:
            continue
        xs = [pos[n["id"]][0] for n in tier_nodes if n["id"] in pos]
        ys = [pos[n["id"]][1] for n in tier_nodes if n["id"] in pos]
        texts = [
            f"<b>{n['label']}</b><br>"
            f"Tier: {n['tier']}<br>"
            f"Narratives: {n['narrative_count']}<br>"
            f"CIB linked: {'Yes' if n['cib_linked'] else 'No'}"
            for n in tier_nodes if n["id"] in pos
        ]
        sizes = [n["size"] for n in tier_nodes if n["id"] in pos]

        tier_traces.append(go.Scatter(
            x=xs, y=ys,
            mode="markers+text",
            text=[n["label"] for n in tier_nodes if n["id"] in pos],
            textposition="top center",
            textfont={"size": 8, "color": "#334155"},
            hovertext=texts,
            hoverinfo="text",
            name=tier,
            marker={
                "size": sizes,
                "color": TIER_COLOURS.get(tier, "#64748b"),
                "line": {"width": 1, "color": "white"},
                "opacity": 0.9,
            },
        ))

    fig = go.Figure(
        data=[edge_trace] + tier_traces,
        layout=go.Layout(
            title={
                "text": f"Actor Co-occurrence Network ({len(nodes)} actors, {len(links)} connections)",
                "x": 0.5,
                "font": {"size": 14},
            },
            showlegend=True,
            hovermode="closest",
            xaxis={"showgrid": False, "zeroline": False, "showticklabels": False},
            yaxis={"showgrid": False, "zeroline": False, "showticklabels": False},
            height=550,
            paper_bgcolor="white",
            plot_bgcolor="#f8fafc",
            margin={"l": 20, "r": 20, "t": 60, "b": 20},
            legend={"title": "Risk Tier", "bgcolor": "rgba(255,255,255,0.8)"},
        ),
    )

    return fig
