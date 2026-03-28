"""Entity repository — CRUD for entities and entity_mentions tables.

Used by the ontology enrichment step after each event is ingested.
"""

from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres
from app.services.logger import get_logger

logger = get_logger("entity_repository")

_PH = "%s" if False else "?"   # resolved at call time via is_postgres()


def _ph() -> str:
    return "%s" if is_postgres() else "?"


def upsert_entity(entity: Dict[str, Any], event_time: str) -> None:
    """Insert entity if new, otherwise increment mention_count and update last_seen."""
    ph = _ph()
    conn = connect()
    try:
        existing = execute(
            conn,
            f"SELECT id FROM entities WHERE entity_id = {ph} AND tenant_id = {ph}",
            (entity["id"], get_tenant_id()),
        ).fetchone()

        if existing is None:
            execute(
                conn,
                f"""
                INSERT INTO entities (entity_id, name, name_normalized, entity_type, first_seen, last_seen, mention_count, tenant_id)
                VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, 1, {ph})
                """,
                (
                    entity["id"],
                    entity["text"],
                    entity["name_normalized"],
                    entity["type"],
                    event_time,
                    event_time,
                    get_tenant_id(),
                ),
            )
        else:
            execute(
                conn,
                f"""
                UPDATE entities
                SET mention_count = mention_count + 1,
                    last_seen = {ph}
                WHERE entity_id = {ph} AND tenant_id = {ph}
                """,
                (event_time, entity["id"], get_tenant_id()),
            )
        conn.commit()
    finally:
        return_connection(conn)


def record_mention(
    event_id: str,
    entity_id: str,
    context: Optional[str],
    created_at: str,
) -> None:
    ph = _ph()
    conn = connect()
    try:
        execute(
            conn,
            f"""
            INSERT INTO entity_mentions (event_id, entity_id, context, created_at, tenant_id)
            VALUES ({ph}, {ph}, {ph}, {ph}, {ph})
            """,
            (event_id, entity_id, context, created_at, get_tenant_id()),
        )
        conn.commit()
    finally:
        return_connection(conn)


def store_entities_for_event(
    event_id: str,
    entities: List[Dict[str, Any]],
    event_time: Optional[str] = None,
) -> None:
    """Upsert all entities from a single event and record their mentions."""
    if not entities:
        return

    ts = event_time or datetime.now(timezone.utc).isoformat()

    for ent in entities:
        try:
            upsert_entity(ent, ts)
            record_mention(
                event_id=event_id,
                entity_id=ent["id"],
                context=None,
                created_at=ts,
            )
        except Exception as exc:
            logger.warning("Failed storing entity %s for event %s: %s", ent.get("text"), event_id, exc)


def get_top_entities(
    entity_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    ph = _ph()
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=ph)
        if entity_type:
            rows = execute(
                conn,
                f"""
                SELECT id, name, entity_type, first_seen, last_seen, mention_count
                       , entity_id
                FROM entities
                WHERE entity_type = {ph} AND {t_clause}
                ORDER BY mention_count DESC
                LIMIT {ph} OFFSET {ph}
                """,
                (entity_type, *t_params, limit, offset),
            ).fetchall()
        else:
            rows = execute(
                conn,
                f"""
                SELECT id, name, entity_type, first_seen, last_seen, mention_count
                       , entity_id
                FROM entities
                WHERE {t_clause}
                ORDER BY mention_count DESC
                LIMIT {ph} OFFSET {ph}
                """,
                (*t_params, limit, offset),
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        return_connection(conn)


def get_entity_events(entity_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Return events associated with a given entity_id via mentions."""
    ph = _ph()
    conn = connect()
    try:
        em_clause, em_params = tenant_clause("em", placeholder=ph)
        ne_clause, ne_params = tenant_clause("ne", placeholder=ph)
        rows = execute(
            conn,
            f"""
            SELECT em.event_id, em.context, em.created_at,
                   ne.source, ne.title, ne.url
            FROM entity_mentions em
            LEFT JOIN narrative_events ne ON ne.event_id = em.event_id AND {ne_clause}
            WHERE em.entity_id = {ph} AND {em_clause}
            ORDER BY em.created_at DESC
            LIMIT {ph}
            """,
            (*ne_params, entity_id, *em_params, limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        return_connection(conn)


def count_entities(entity_type: Optional[str] = None) -> int:
    ph = _ph()
    conn = connect()
    try:
        t_clause, t_params = tenant_clause(placeholder=ph)
        if entity_type:
            row = execute(
                conn,
                f"SELECT COUNT(*) AS total FROM entities WHERE entity_type = {ph} AND {t_clause}",
                (entity_type, *t_params),
            ).fetchone()
        else:
            row = execute(conn, f"SELECT COUNT(*) AS total FROM entities WHERE {t_clause}", t_params).fetchone()
        return row["total"] if row else 0
    finally:
        return_connection(conn)
