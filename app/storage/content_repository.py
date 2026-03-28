from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.database import get_connection
from app.storage.sql_backend import execute, scalar


def create_content_format(
    *,
    narrative_id: int,
    response_id: int,
    format_type: str,
    content: str,
    word_count: int,
    char_count: int,
    quality_score: float,
    generation_trace_json: str | None = None,
    factual_review_status: str = "PENDING_REVIEW",
    factual_review_notes: str = "",
    strategy_id: str | None = None,
) -> Optional[int]:
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO content_formats
        (narrative_id, response_id, format_type, content, word_count,
         char_count, quality_score, generation_trace_json, factual_review_status,
         factual_review_notes, strategy_id, approval_status, created_at, tenant_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,'PENDING',?,?)
        """,
        (
            narrative_id,
            response_id,
            format_type,
            content,
            word_count,
            char_count,
            quality_score,
            generation_trace_json,
            factual_review_status,
            factual_review_notes,
            strategy_id,
            datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()
    row = execute(conn, "SELECT last_insert_rowid() AS id").fetchone()
    return scalar(row, "id") or scalar(row)


def list_content_formats_for_narrative(narrative_id: int) -> List[Dict[str, Any]]:
    conn = get_connection()
    t_clause, t_params = tenant_clause("cf")
    rows = execute(
        conn,
        f"""
        SELECT id, format_type, content, word_count, char_count,
               quality_score, approval_status, created_at,
               generation_trace_json, factual_review_status, factual_review_notes,
               strategy_id
        FROM content_formats cf
        WHERE narrative_id = ? AND {t_clause}
        ORDER BY created_at DESC
        """,
        (narrative_id, *t_params),
    ).fetchall()
    return [dict(row) for row in rows]


def list_pending_content_formats(limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_connection()
    cf_clause, cf_params = tenant_clause("cf")
    gn_clause, gn_params = tenant_clause("gn")
    rows = execute(
        conn,
        f"""
        SELECT cf.id, cf.narrative_id, cf.format_type, cf.content,
               cf.quality_score, cf.approval_status, cf.created_at,
               cf.generation_trace_json, cf.factual_review_status,
               cf.factual_review_notes, cf.strategy_id,
               gn.risk_level
        FROM content_formats cf
        JOIN generated_narratives gn ON gn.id = cf.narrative_id
        WHERE cf.approval_status = 'PENDING' AND {cf_clause} AND {gn_clause}
        ORDER BY gn.risk_level DESC, cf.quality_score DESC
        LIMIT ?
        """,
        (*cf_params, *gn_params, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def get_content_format_content(format_id: int) -> str:
    conn = get_connection()
    row = execute(
        conn,
        "SELECT content FROM content_formats WHERE id = ? AND tenant_id = ? LIMIT 1",
        (format_id, get_tenant_id()),
    ).fetchone()
    return (scalar(row, "content") or scalar(row) or "") if row else ""


def update_latest_materialized_asset(
    *,
    narrative_id: int,
    format_type: str,
    fields: Dict[str, Any],
) -> None:
    if not fields:
        return

    conn = get_connection()
    columns = ", ".join(f"{column} = ?" for column in fields)
    params = list(fields.values()) + [narrative_id, format_type, get_tenant_id()]
    execute(
        conn,
        f"""
        UPDATE content_formats
        SET {columns}
        WHERE id = (
            SELECT id
            FROM content_formats
            WHERE narrative_id = ? AND format_type = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT 1
        )
        """,
        tuple(params),
    )
    conn.commit()


def create_prompt_framing_hint(
    *,
    narrative_id: int,
    format_type: str,
    framing_hint: str,
    test_id: Optional[str],
    winner_score: float,
    created_at: Optional[str] = None,
) -> None:
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO prompt_framing_hints
            (narrative_id, format_type, framing_hint, test_id, winner_score, created_at, tenant_id)
        VALUES (?,?,?,?,?,?,?)
        """,
        (
            narrative_id,
            format_type,
            framing_hint,
            test_id,
            winner_score,
            created_at or datetime.now(timezone.utc).isoformat(),
            get_tenant_id(),
        ),
    )
    conn.commit()


def list_prompt_framing_hints(
    narrative_id: int,
    format_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = get_connection()
    tenant_id = get_tenant_id()
    if format_type:
        rows = execute(
            conn,
            """
            SELECT framing_hint, format_type, created_at, winner_score
            FROM prompt_framing_hints
            WHERE narrative_id = ? AND format_type = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (narrative_id, format_type, tenant_id),
        ).fetchall()
    else:
        rows = execute(
            conn,
            """
            SELECT framing_hint, format_type, created_at, winner_score
            FROM prompt_framing_hints
            WHERE narrative_id = ? AND tenant_id = ?
            ORDER BY created_at DESC
            LIMIT 10
            """,
            (narrative_id, tenant_id),
        ).fetchall()
    return [dict(row) for row in rows]
