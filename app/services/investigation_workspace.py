from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.intelligence.narrative_mutation import get_narrative_mutations
from app.services.tenant_context import get_tenant_id
from app.services.trajectory_tracker import get_trajectory
from app.storage.lineage_repository import export_lineage_report
from app.storage.db_provider import connect, return_connection


def add_annotation(narrative_id: int, analyst_id: str, note: str) -> Dict[str, Any]:
    conn = connect()
    try:
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO narrative_annotations
            (narrative_id, analyst_id, note, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (narrative_id, analyst_id, note.strip(), now, get_tenant_id()),
        )
        conn.commit()
        return {
            "id": cur.lastrowid,
            "narrative_id": narrative_id,
            "analyst_id": analyst_id,
            "note": note.strip(),
            "created_at": now,
        }
    finally:
        return_connection(conn)


def list_annotations(narrative_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, narrative_id, analyst_id, note, created_at, updated_at
            FROM narrative_annotations
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (narrative_id, get_tenant_id(), limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        return_connection(conn)


def create_snapshot(narrative_id: int, analyst_id: str, title: str) -> Dict[str, Any]:
    summary = build_evidence_pack(narrative_id)
    conn = connect()
    try:
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO investigation_snapshots
            (narrative_id, analyst_id, title, summary_json, created_at, tenant_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                narrative_id,
                analyst_id,
                title.strip(),
                json.dumps(summary),
                now,
                get_tenant_id(),
            ),
        )
        conn.commit()
        return {
            "id": cur.lastrowid,
            "narrative_id": narrative_id,
            "analyst_id": analyst_id,
            "title": title.strip(),
            "created_at": now,
            "summary": summary,
        }
    finally:
        return_connection(conn)


def list_snapshots(narrative_id: int, limit: int = 20) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id, narrative_id, analyst_id, title, summary_json, created_at
            FROM investigation_snapshots
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (narrative_id, get_tenant_id(), limit),
        ).fetchall()
        results = []
        for row in rows:
            record = dict(row)
            try:
                record["summary"] = json.loads(record.get("summary_json") or "{}")
            except Exception:
                record["summary"] = {}
            results.append(record)
        return results
    finally:
        return_connection(conn)


def build_evidence_pack(narrative_id: int) -> Dict[str, Any]:
    conn = connect()
    try:
        narrative = conn.execute(
            """
            SELECT id, label, risk_level, velocity, created_at, posts_json, actors_json
            FROM generated_narratives
            WHERE id = ? AND tenant_id = ?
            """,
            (narrative_id, get_tenant_id()),
        ).fetchone()
        deployment_count = _count_for(conn, "response_deployments", narrative_id)
        format_count = _count_for(conn, "content_formats", narrative_id)
        annotation_count = _count_for(conn, "narrative_annotations", narrative_id)
    finally:
        return_connection(conn)

    narrative_record = dict(narrative) if narrative else {}
    try:
        label = json.loads(narrative_record.get("label") or "{}")
    except Exception:
        label = {"raw_label": narrative_record.get("label")}
    try:
        posts = json.loads(narrative_record.get("posts_json") or "[]")
    except Exception:
        posts = []
    try:
        actors = json.loads(narrative_record.get("actors_json") or "[]")
    except Exception:
        actors = []

    trajectory = get_trajectory(narrative_id)
    mutations = get_narrative_mutations(narrative_id)
    lineage_report = export_lineage_report(target_type="narrative", target_id=str(narrative_id))
    lineage_chain = lineage_report.get("chain", [])
    provenance_summary = {
        "edge_count": lineage_report.get("edge_count", 0),
        "operations": sorted({edge.get("operation") for edge in lineage_chain if edge.get("operation")}),
        "source_types": sorted({edge.get("source_type") for edge in lineage_chain if edge.get("source_type")}),
        "generated_at": lineage_report.get("generated_at"),
    }
    return {
        "narrative": {
            "id": narrative_record.get("id"),
            "label": label,
            "risk_level": narrative_record.get("risk_level"),
            "velocity": narrative_record.get("velocity"),
            "created_at": narrative_record.get("created_at"),
        },
        "summary": {
            "post_count": len(posts),
            "actor_count": len(actors),
            "deployment_count": deployment_count,
            "format_count": format_count,
            "annotation_count": annotation_count,
            "trajectory_points": len(trajectory),
            "mutation_count": len(mutations),
        },
        "evidence_samples": posts[:10],
        "actors": actors[:10],
        "trajectory": trajectory,
        "mutations": mutations[:10],
        "provenance": {
            "summary": provenance_summary,
            "lineage_report": lineage_report,
        },
    }


def _count_for(conn, table_name: str, narrative_id: int) -> int:
    row = conn.execute(
        f"SELECT COUNT(*) AS count FROM {table_name} WHERE narrative_id = ? AND tenant_id = ?",
        (narrative_id, get_tenant_id()),
    ).fetchone()
    return int(row["count"]) if row else 0
