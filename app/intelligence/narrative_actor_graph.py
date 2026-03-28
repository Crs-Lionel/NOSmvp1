"""Narrative actor graph — co-occurrence network with influence scoring.

Builds a weighted actor graph from narrative data:
  - Nodes  = actors (parties, orgs, governments, individuals)
  - Edges  = co-occurrence in the same narrative cluster
  - Weight = frequency of co-occurrence
  - Score  = PageRank influence score

Used by campaign_tracker.py to identify which actor cluster is driving
a campaign and to surface the most influential actors in the network.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from app.services.logger import get_logger

logger = get_logger("narrative_actor_graph")

try:
    import networkx as nx
    _NX_AVAILABLE = True
except ImportError:
    _NX_AVAILABLE = False
    logger.debug("networkx not installed — actor graph will use fallback scoring")


def build_actor_graph(
    actor_lists: List[List[str]],
) -> Any:
    """Build a weighted co-occurrence graph from lists of actors per narrative.

    Args:
        actor_lists: List of actor lists — one per narrative cluster.
                     e.g. [["BJP", "RSS"], ["BJP", "INC"], ["RSS"]]

    Returns:
        networkx.Graph if networkx is available, else a dict-of-dicts adjacency.
    """
    if _NX_AVAILABLE:
        G = nx.Graph()
        for actors in actor_lists:
            unique = list(set(actors))
            for a in unique:
                if not G.has_node(a):
                    G.add_node(a, appearances=0)
                G.nodes[a]["appearances"] = G.nodes[a].get("appearances", 0) + 1
            for i, a in enumerate(unique):
                for b in unique[i + 1:]:
                    if G.has_edge(a, b):
                        G[a][b]["weight"] += 1
                    else:
                        G.add_edge(a, b, weight=1)
        return G
    else:
        # Fallback: adjacency dict
        adjacency: Dict[str, Dict[str, int]] = {}
        appearances: Dict[str, int] = {}
        for actors in actor_lists:
            unique = list(set(actors))
            for a in unique:
                appearances[a] = appearances.get(a, 0) + 1
            for i, a in enumerate(unique):
                for b in unique[i + 1:]:
                    adjacency.setdefault(a, {})[b] = adjacency.get(a, {}).get(b, 0) + 1
                    adjacency.setdefault(b, {})[a] = adjacency.get(b, {}).get(a, 0) + 1
        return {"adjacency": adjacency, "appearances": appearances}


def get_influence_scores(graph: Any) -> Dict[str, float]:
    """Compute PageRank influence scores for all actors in the graph.

    Returns {actor_name: influence_score}, sorted descending.
    Higher score = more central/influential in the narrative network.
    """
    if _NX_AVAILABLE and isinstance(graph, nx.Graph):
        if len(graph.nodes) == 0:
            return {}
        try:
            pr = nx.pagerank(graph, weight="weight", alpha=0.85)
            return dict(sorted(pr.items(), key=lambda x: x[1], reverse=True))
        except Exception as exc:
            logger.debug("PageRank failed: %s", exc)
            # Fallback to degree centrality
            dc = nx.degree_centrality(graph)
            return dict(sorted(dc.items(), key=lambda x: x[1], reverse=True))
    else:
        # Fallback: normalize by appearance count
        if isinstance(graph, dict):
            appearances = graph.get("appearances", {})
            total = sum(appearances.values()) or 1
            return {a: c / total for a, c in sorted(appearances.items(), key=lambda x: x[1], reverse=True)}
        return {}


def get_top_actors(graph: Any, limit: int = 10) -> List[Tuple[str, float]]:
    """Return top N actors by influence score as (name, score) tuples."""
    scores = get_influence_scores(graph)
    return list(scores.items())[:limit]


def detect_actor_communities(graph: Any) -> List[List[str]]:
    """Detect clusters of co-acting actors (communities in the graph).

    Returns list of communities (each community is a list of actor names).
    Useful for identifying coordinated actor groups.
    """
    if not _NX_AVAILABLE or not isinstance(graph, nx.Graph):
        return []
    if len(graph.nodes) < 3:
        return [list(graph.nodes)]
    try:
        from networkx.algorithms.community import greedy_modularity_communities
        communities = greedy_modularity_communities(graph, weight="weight")
        return [sorted(c) for c in communities]
    except Exception:
        # Fall back to connected components
        return [sorted(c) for c in nx.connected_components(graph)]


def summarize_actor_network(actor_lists: List[List[str]]) -> Dict[str, Any]:
    """One-call summary: build graph, compute influence, detect communities.

    Args:
        actor_lists: One list of actors per narrative cluster.

    Returns dict with:
        - top_actors: [(name, score), ...]
        - communities: [[actor, ...], ...]
        - node_count: int
        - edge_count: int
    """
    graph = build_actor_graph(actor_lists)

    if _NX_AVAILABLE and isinstance(graph, nx.Graph):
        node_count = graph.number_of_nodes()
        edge_count = graph.number_of_edges()
    else:
        adj = graph.get("adjacency", {}) if isinstance(graph, dict) else {}
        node_count = len(adj)
        edge_count = sum(len(v) for v in adj.values()) // 2

    top = get_top_actors(graph, limit=10)
    communities = detect_actor_communities(graph)

    return {
        "top_actors": [{"actor": a, "influence": round(s, 4)} for a, s in top],
        "communities": communities,
        "node_count": node_count,
        "edge_count": edge_count,
    }
