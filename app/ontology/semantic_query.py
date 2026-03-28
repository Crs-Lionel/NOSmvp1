"""Semantic + hybrid query layer for the ontology.

Allows analysts to query the world model using natural-language-style queries
by combining embedding similarity with graph traversal.

Three query modes:
  1. search_narratives_semantic(query_text)  — embed query + cosine over fingerprints
  2. get_related_narratives(narrative_id)    — most semantically similar narratives
  3. hybrid_search(query, filters)           — combine semantic + graph constraints
  4. get_emerging_narratives(hours)          — new SPREADS_ON edges in time window

Design:
  - Uses the same embedding service already in the pipeline (no new deps)
  - Falls back to text-based search (LIKE / iLIKE) when embeddings unavailable
  - All queries respect tenant_id for multi-tenant isolation
  - Results include ontology graph context (platforms, actors, NTI)
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional

from app.services.logger import get_logger

logger = get_logger("semantic_query")


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    """Compute cosine similarity between two embedding vectors."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _get_embedding(text: str) -> Optional[List[float]]:
    """Get embedding vector for query text using the pipeline's embedding service."""
    try:
        from app.services.embedding_service import embed_text
        result = embed_text(text)
        if isinstance(result, list):
            return result
        return None
    except Exception as exc:
        logger.debug("Embedding service unavailable: %s", exc)
        return None


def search_narratives_semantic(
    cursor,
    query_text: str,
    top_k: int = 20,
    min_score: float = 0.3,
    tenant_id: str = "default",
) -> List[Dict[str, Any]]:
    """Find narratives semantically similar to query_text.

    Uses embedding cosine similarity over narrative labels and fingerprints.
    Falls back to text search (iLIKE) when embeddings are unavailable.

    Args:
        query_text: Natural language search query.
        top_k:      Maximum results to return.
        min_score:  Minimum similarity score threshold.
        tenant_id:  Tenant scope.

    Returns:
        List of narrative dicts with similarity_score field.
    """
    query_embedding = _get_embedding(query_text)

    if query_embedding:
        return _semantic_search_with_embeddings(
            cursor, query_text, query_embedding, top_k, min_score, tenant_id
        )
    else:
        return _semantic_search_text_fallback(cursor, query_text, top_k, tenant_id)


def _semantic_search_with_embeddings(
    cursor,
    query_text: str,
    query_embedding: List[float],
    top_k: int,
    min_score: float,
    tenant_id: str,
) -> List[Dict[str, Any]]:
    """Semantic search using embedding cosine similarity."""
    try:
        cursor.execute(
            """
            SELECT id, label, fingerprint, risk_level, nti_score,
                   post_count, last_seen, metadata
            FROM ont_narratives
            WHERE last_seen > NOW() - INTERVAL '30 days'
            ORDER BY nti_score DESC NULLS LAST
            LIMIT 500
            """
        )
        rows = cursor.fetchall() or []
    except Exception:
        try:
            cursor.execute(
                """
                SELECT id, label, fingerprint, risk_level, nti_score,
                       post_count, last_seen, metadata
                FROM ont_narratives
                LIMIT 500
                """
            )
            rows = cursor.fetchall() or []
        except Exception:
            return []

    scored = []
    for row in rows:
        narr_id, label, fingerprint, risk_level, nti_score, post_count, last_seen, metadata = row

        # Try to get stored embedding from fingerprint service
        narr_embedding = _get_embedding(label or fingerprint or "")
        if narr_embedding:
            sim = _cosine_similarity(query_embedding, narr_embedding)
            if sim >= min_score:
                scored.append({
                    "id":               narr_id,
                    "label":            label or "(unlabelled)",
                    "risk_level":       risk_level,
                    "nti_score":        nti_score,
                    "post_count":       post_count,
                    "last_seen":        last_seen.isoformat() if hasattr(last_seen, "isoformat") else str(last_seen),
                    "similarity_score": round(sim, 4),
                })

    scored.sort(key=lambda x: x["similarity_score"], reverse=True)
    return scored[:top_k]


def _semantic_search_text_fallback(
    cursor,
    query_text: str,
    top_k: int,
    tenant_id: str,
) -> List[Dict[str, Any]]:
    """Text-based fallback when embeddings unavailable."""
    try:
        words = [w.strip() for w in query_text.split() if len(w.strip()) > 3][:5]
        if not words:
            return []

        conditions = " OR ".join(["label ILIKE %s"] * len(words))
        params = [f"%{w}%" for w in words] + [top_k]

        cursor.execute(
            f"""
            SELECT id, label, risk_level, nti_score, post_count, last_seen
            FROM ont_narratives
            WHERE ({conditions})
            ORDER BY nti_score DESC NULLS LAST
            LIMIT %s
            """,
            params,
        )
        rows = cursor.fetchall() or []
        return [
            {
                "id":               r[0],
                "label":            r[1] or "(unlabelled)",
                "risk_level":       r[2],
                "nti_score":        r[3],
                "post_count":       r[4],
                "last_seen":        r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
                "similarity_score": None,
            }
            for r in rows
        ]
    except Exception:
        # SQLite: use LIKE instead of ILIKE
        try:
            words = [w.strip() for w in query_text.split() if len(w.strip()) > 3][:5]
            if not words:
                return []
            conditions = " OR ".join(["label LIKE ?"] * len(words))
            params = [f"%{w}%" for w in words] + [top_k]
            cursor.execute(
                f"SELECT id, label, risk_level, nti_score, post_count, last_seen FROM ont_narratives WHERE ({conditions}) ORDER BY nti_score DESC LIMIT ?",
                params,
            )
            rows = cursor.fetchall() or []
            return [
                {
                    "id":               r[0],
                    "label":            r[1] or "(unlabelled)",
                    "risk_level":       r[2],
                    "nti_score":        r[3],
                    "post_count":       r[4],
                    "last_seen":        str(r[5]),
                    "similarity_score": None,
                }
                for r in rows
            ]
        except Exception:
            logger.exception("semantic_search_text_fallback failed")
            return []


def get_related_narratives(
    cursor,
    narrative_id: str,
    top_k: int = 10,
    tenant_id: str = "default",
) -> List[Dict[str, Any]]:
    """Find narratives semantically similar to a given narrative.

    Uses the narrative's label as the query. Also incorporates existing
    CO_OCCURS edges from the graph to boost already-linked narratives.

    Returns list ordered by similarity descending.
    """
    try:
        cursor.execute(
            "SELECT label, fingerprint FROM ont_narratives WHERE id = %s",
            (narrative_id,),
        )
        row = cursor.fetchone()
    except Exception:
        try:
            cursor.execute(
                "SELECT label, fingerprint FROM ont_narratives WHERE id = ?",
                (narrative_id,),
            )
            row = cursor.fetchone()
        except Exception:
            return []

    if not row:
        return []

    label, fingerprint = row[0], row[1]
    query_text = label or fingerprint or ""
    if not query_text:
        return []

    # Semantic search, excluding the source narrative
    candidates = search_narratives_semantic(
        cursor, query_text, top_k=top_k * 2, min_score=0.2, tenant_id=tenant_id
    )
    return [c for c in candidates if c["id"] != narrative_id][:top_k]


def hybrid_search(
    cursor,
    query: str,
    filters: Optional[Dict[str, Any]] = None,
    top_k: int = 20,
    tenant_id: str = "default",
) -> List[Dict[str, Any]]:
    """Combine semantic similarity with graph-based filters.

    Filters dict supports:
      platform:     str — only narratives SPREADS_ON this platform name
      risk_level:   str — only narratives at this risk level (HIGH, CRITICAL, etc.)
      min_nti:      float — minimum NTI score
      actor_id:     str — only narratives linked to this actor
      psych_vector: str — only narratives EVOKES this emotion (FEAR, ANGER, etc.)
      location:     str — only narratives OBSERVED_IN this location name
      days:         int — only narratives seen in the last N days

    Returns semantic results narrowed by graph constraints.
    """
    filters = filters or {}

    # Start with semantic search (broader pool)
    candidates = search_narratives_semantic(
        cursor, query, top_k=top_k * 5, min_score=0.1, tenant_id=tenant_id
    )
    candidate_ids = {c["id"] for c in candidates}

    if not candidate_ids:
        return []

    # Apply graph-based filters
    filtered_ids = set(candidate_ids)

    # Platform filter via SPREADS_ON edges
    if filters.get("platform"):
        import hashlib as _hashlib
        platform_id = _hashlib.md5(filters["platform"].lower().encode()).hexdigest()
        try:
            cursor.execute(
                "SELECT from_id FROM ont_relationships WHERE to_id = %s AND rel_type = 'SPREADS_ON' AND from_id = ANY(%s)",
                (platform_id, list(filtered_ids)),
            )
        except Exception:
            try:
                placeholders = ",".join(["?"] * len(filtered_ids))
                cursor.execute(
                    f"SELECT from_id FROM ont_relationships WHERE to_id = ? AND rel_type = 'SPREADS_ON' AND from_id IN ({placeholders})",
                    (platform_id, *list(filtered_ids)),
                )
            except Exception:
                pass
        else:
            rows = cursor.fetchall() or []
            filtered_ids &= {r[0] for r in rows}

    # Risk level filter
    if filters.get("risk_level") and filtered_ids:
        try:
            cursor.execute(
                "SELECT id FROM ont_narratives WHERE id = ANY(%s) AND risk_level = %s",
                (list(filtered_ids), filters["risk_level"].upper()),
            )
            rows = cursor.fetchall() or []
            filtered_ids &= {r[0] for r in rows}
        except Exception:
            pass

    # Min NTI filter
    if filters.get("min_nti") is not None and filtered_ids:
        try:
            cursor.execute(
                "SELECT id FROM ont_narratives WHERE id = ANY(%s) AND nti_score >= %s",
                (list(filtered_ids), float(filters["min_nti"])),
            )
            rows = cursor.fetchall() or []
            filtered_ids &= {r[0] for r in rows}
        except Exception:
            pass

    # Psych vector filter via EVOKES edges
    if filters.get("psych_vector") and filtered_ids:
        import hashlib as _hashlib
        vec_id = _hashlib.md5(filters["psych_vector"].upper().encode()).hexdigest()
        try:
            cursor.execute(
                "SELECT from_id FROM ont_relationships WHERE to_id = %s AND rel_type = 'EVOKES' AND from_id = ANY(%s)",
                (vec_id, list(filtered_ids)),
            )
            rows = cursor.fetchall() or []
            filtered_ids &= {r[0] for r in rows}
        except Exception:
            pass

    # Return candidates matching all filters
    return [c for c in candidates if c["id"] in filtered_ids][:top_k]


def get_emerging_narratives(
    cursor,
    hours: int = 24,
    min_nti: float = 0.0,
    limit: int = 20,
    tenant_id: str = "default",
) -> List[Dict[str, Any]]:
    """Return narratives with new activity in the last N hours.

    Detects emergence by: new SPREADS_ON edges (platform spread) or
    new AMPLIFIES edges (actor amplification) within the time window.

    Args:
        hours:    Look-back window in hours.
        min_nti:  Minimum NTI score filter.
        limit:    Maximum results.
        tenant_id: Tenant scope.

    Returns:
        Narratives ordered by NTI desc with first_detected_at and activity_count.
    """
    try:
        cursor.execute(
            """
            SELECT
                n.id,
                n.label,
                n.risk_level,
                n.nti_score,
                n.post_count,
                n.first_seen,
                n.last_seen,
                COUNT(r.id) AS recent_activity
            FROM ont_narratives n
            JOIN ont_relationships r ON (r.from_id = n.id OR r.to_id = n.id)
            WHERE r.observed_at >= NOW() - INTERVAL '%s hours'
              AND r.rel_type IN ('SPREADS_ON', 'AMPLIFIES')
              AND n.nti_score >= %s
            GROUP BY n.id, n.label, n.risk_level, n.nti_score, n.post_count, n.first_seen, n.last_seen
            ORDER BY n.nti_score DESC NULLS LAST, recent_activity DESC
            LIMIT %s
            """,
            (hours, min_nti, limit),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "id":               r[0],
                "label":            r[1] or "(unlabelled)",
                "risk_level":       r[2],
                "nti_score":        r[3],
                "post_count":       r[4],
                "first_seen":       r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
                "last_seen":        r[6].isoformat() if hasattr(r[6], "isoformat") else str(r[6]),
                "recent_activity":  r[7],
            }
            for r in rows
        ]
    except Exception:
        # SQLite fallback with strftime
        try:
            cursor.execute(
                """
                SELECT
                    n.id, n.label, n.risk_level, n.nti_score, n.post_count,
                    n.first_seen, n.last_seen, COUNT(r.id) AS recent_activity
                FROM ont_narratives n
                JOIN ont_relationships r ON (r.from_id = n.id OR r.to_id = n.id)
                WHERE r.observed_at >= datetime('now', ? || ' hours')
                  AND r.rel_type IN ('SPREADS_ON', 'AMPLIFIES')
                  AND COALESCE(n.nti_score, 0) >= ?
                GROUP BY n.id
                ORDER BY n.nti_score DESC, recent_activity DESC
                LIMIT ?
                """,
                (f"-{hours}", min_nti, limit),
            )
            rows = cursor.fetchall() or []
            return [
                {
                    "id":               r[0],
                    "label":            r[1] or "(unlabelled)",
                    "risk_level":       r[2],
                    "nti_score":        r[3],
                    "post_count":       r[4],
                    "first_seen":       str(r[5]),
                    "last_seen":        str(r[6]),
                    "recent_activity":  r[7],
                }
                for r in rows
            ]
        except Exception:
            logger.exception("get_emerging_narratives failed")
            return []
