from __future__ import annotations

import json
from collections import Counter
from typing import Any, Dict, List

from app.dashboard.common import parse_label_json
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection


PIPELINE_STAGES: List[Dict[str, str]] = [
    {
        "stage_id": "source_normalization",
        "name": "Source Normalization",
        "purpose": "Normalize raw events into tenant-safe, comparable narrative signals.",
    },
    {
        "stage_id": "deduplication",
        "name": "Deduplication",
        "purpose": "Collapse exact and near-duplicate content before clustering.",
    },
    {
        "stage_id": "clustering",
        "name": "Narrative Clustering",
        "purpose": "Group related signals into candidate narrative clusters.",
    },
    {
        "stage_id": "labeling",
        "name": "Narrative Labeling",
        "purpose": "Generate a structured title, description, and risk framing for each cluster.",
    },
    {
        "stage_id": "prioritization",
        "name": "NTI Prioritization",
        "purpose": "Score narrative urgency, confidence, and escalation posture.",
    },
]


def get_detection_readiness(limit: int = 100) -> Dict[str, Any]:
    records = _load_recent_narratives(limit=limit)
    metrics = _evaluate_records(records)
    return {
        "pipeline_stages": PIPELINE_STAGES,
        "evaluation_window": {"narratives_evaluated": len(records), "limit": limit},
        "metrics": metrics,
    }


def _load_recent_narratives(limit: int) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, label, posts_json, created_at
            FROM generated_narratives
            WHERE tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (get_tenant_id(), limit),
        ).fetchall()
        results = []
        for row in rows:
            record = dict(row)
            parsed = parse_label_json(record.get("label"))
            record["parsed_label"] = parsed
            try:
                posts = json.loads(record.get("posts_json") or "[]")
            except Exception:
                posts = []
            record["cluster_size"] = len(posts)
            record["title"] = str(parsed.get("narrative_title") or "").strip()
            record["description"] = str(parsed.get("narrative_description") or "").strip()
            results.append(record)
        return results
    finally:
        return_connection(conn)


def _evaluate_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = max(1, len(records))
    titles = [record["title"] for record in records if record.get("title")]
    title_counts = Counter(titles)
    duplicate_titles = sum(count - 1 for count in title_counts.values() if count > 1)
    empty_titles = sum(1 for record in records if not record.get("title"))
    empty_descriptions = sum(1 for record in records if not record.get("description"))
    large_clusters = sum(1 for record in records if record.get("cluster_size", 0) >= 20)
    tiny_clusters = sum(1 for record in records if record.get("cluster_size", 0) <= 1)

    return {
        "label_quality": {
            "title_coverage_rate": round(((total - empty_titles) / total) * 100, 1),
            "description_coverage_rate": round(((total - empty_descriptions) / total) * 100, 1),
            "empty_title_count": empty_titles,
            "empty_description_count": empty_descriptions,
        },
        "duplication_rate": {
            "duplicate_title_count": duplicate_titles,
            "duplicate_title_rate": round((duplicate_titles / total) * 100, 1),
        },
        "clustering_quality": {
            "average_cluster_size": round(
                sum(record.get("cluster_size", 0) for record in records) / total, 2
            ),
            "large_cluster_count": large_clusters,
            "single_post_cluster_count": tiny_clusters,
        },
        "merge_split_heuristics": {
            "potential_false_merge_rate": round((large_clusters / total) * 100, 1),
            "potential_false_split_rate": round((tiny_clusters / total) * 100, 1),
            "method": "Heuristic proxy based on cluster size extremes; use for internal quality review only.",
        },
    }
