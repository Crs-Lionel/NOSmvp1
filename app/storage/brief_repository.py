from __future__ import annotations

import json
from typing import Any, Dict, Optional

from app.services.tenant_context import get_tenant_id
from app.storage.database import get_connection
from app.storage.sql_backend import execute, scalar


def get_latest_brief(narrative_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = execute(
        conn,
        """
        SELECT ab.brief_json, ab.version, ab.generated_at
        FROM analyst_briefs ab
        JOIN generated_narratives gn ON gn.id = ab.narrative_id
        WHERE ab.narrative_id = ? AND gn.tenant_id = ?
        ORDER BY generated_at DESC
        LIMIT 1
        """,
        (narrative_id, get_tenant_id()),
    ).fetchone()
    if row is None:
        return None
    try:
        brief = json.loads(scalar(row, "brief_json") or scalar(row) or "")
    except Exception:
        return None
    brief["_version"] = scalar(row, "version")
    brief["_generated_at"] = scalar(row, "generated_at")
    return brief


def get_next_brief_version(narrative_id: int) -> int:
    conn = get_connection()
    row = execute(
        conn,
        """
        SELECT MAX(ab.version) AS version
        FROM analyst_briefs ab
        JOIN generated_narratives gn ON gn.id = ab.narrative_id
        WHERE ab.narrative_id = ? AND gn.tenant_id = ?
        """,
        (narrative_id, get_tenant_id()),
    ).fetchone()
    version = scalar(row, "version") if row else None
    return int(version) + 1 if version is not None else 1


def create_brief(narrative_id: int, brief: Dict[str, Any]) -> None:
    conn = get_connection()
    execute(
        conn,
        """
        INSERT INTO analyst_briefs (narrative_id, brief_json, version, generated_at, tenant_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            narrative_id,
            json.dumps(brief),
            brief.get("version", 1),
            brief.get("generated_at"),
            get_tenant_id(),
        ),
    )
    conn.commit()
