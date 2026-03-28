import json
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from app.config import settings as settings_module
from app.schemas import EventRecord
from app.services.normalizer import normalize_event
from app.services.tenant_context import get_tenant_id, is_multi_tenant_enabled
from app.storage.db_provider import close_pool, connect, return_connection
from app.storage.migration_runner import run_migrations
from app.storage.sql_backend import execute, is_postgres, scalar

_thread_connections = threading.local()
conn = None
_conn_signature = None
_all_connections = []


class CursorProxy:
    def execute(self, *args, **kwargs):
        return execute(get_connection(), *args, **kwargs)


cursor = CursorProxy()


def _connection_signature():
    settings = settings_module.get_settings()
    return (
        settings.database_backend,
        str(settings.database_path),
        settings.database_url,
    )


def get_connection():
    global conn, _conn_signature
    desired_signature = _connection_signature()
    existing_conn = getattr(_thread_connections, "conn", None)
    existing_signature = getattr(_thread_connections, "signature", None)

    if existing_conn is None or existing_signature != desired_signature:
        if existing_conn is not None:
            try:
                return_connection(existing_conn)
            except Exception:
                pass
        existing_conn = connect()
        _thread_connections.conn = existing_conn
        _thread_connections.signature = desired_signature
        _all_connections.append(existing_conn)
        conn = existing_conn
        _conn_signature = desired_signature
        return existing_conn

    try:
        existing_conn.execute("SELECT 1")
        conn = existing_conn
        _conn_signature = desired_signature
        return existing_conn
    except Exception:
        existing_conn = connect()
        _thread_connections.conn = existing_conn
        _thread_connections.signature = desired_signature
        _all_connections.append(existing_conn)
        conn = existing_conn
        _conn_signature = desired_signature
        return existing_conn


def reset_connection():
    global conn, _conn_signature
    existing_conn = getattr(_thread_connections, "conn", None)
    if existing_conn is not None:
        try:
            return_connection(existing_conn)
        except Exception:
            pass
    _thread_connections.conn = None
    _thread_connections.signature = None
    conn = None
    _conn_signature = None


def close_all_connections():
    global conn, _conn_signature, _all_connections
    seen = set()
    for connection in list(_all_connections):
        if id(connection) in seen:
            continue
        seen.add(id(connection))
        try:
            return_connection(connection)
        except Exception:
            pass
        try:
            connection.close()
        except Exception:
            pass
    _all_connections = []
    _thread_connections.conn = None
    _thread_connections.signature = None
    conn = None
    _conn_signature = None
    close_pool()


@contextmanager
def get_cursor():
    """Context manager that yields a committed, auto-returned DB cursor.

    Usage:
        from app.storage.database import get_cursor
        with get_cursor() as cursor:
            cursor.execute(...)

    The connection is committed and returned to the pool on exit.
    On exception the connection is still returned (caller must handle rollback if needed).
    """
    conn = connect()
    try:
        cur = conn.cursor()
        yield cur
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        return_connection(conn)


def init_db():
    active_conn = get_connection()
    active_cursor = active_conn.cursor()
    run_migrations(active_cursor)
    validate_multi_tenant_schema(active_cursor)
    active_conn.commit()


def _table_has_column(active_cursor, table_name: str, column_name: str) -> bool:
    if is_postgres():
        row = execute(
            active_cursor,
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_name = ? AND column_name = ?
            LIMIT 1
            """,
            (table_name, column_name),
        ).fetchone()
        return row is not None

    rows = execute(active_cursor, f"PRAGMA table_info({table_name})").fetchall()
    return any(row[1] == column_name for row in rows)


def _table_exists(active_cursor, table_name: str) -> bool:
    if is_postgres():
        row = execute(
            active_cursor,
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_name = ?
            LIMIT 1
            """,
            (table_name,),
        ).fetchone()
        return row is not None

    row = execute(
        active_cursor,
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def validate_multi_tenant_schema(active_cursor=None) -> None:
    if not is_multi_tenant_enabled():
        return

    managed_cursor = active_cursor is None
    if managed_cursor:
        active_conn = get_connection()
        active_cursor = active_conn.cursor()

    required_tenant_tables = [
        "narrative_events",
        "generated_narratives",
        "generated_responses",
        "response_deployments",
        "content_formats",
        "approval_audit",
        "roi_snapshots",
        "narrative_trajectory",
        "entities",
        "entity_mentions",
        "source_reliability",
        "nti_scores",
        "nti_weight_sets",
        "actor_identities",
        "actor_narrative_links",
        "campaign_profiles",
        "collector_runs",
        "dead_letter_events",
        "audit_log",
        "event_queue",
        "lifecycle_transitions",
        "analyst_briefs",
        "ab_test_assignments",
        "ab_test_results",
        "narrative_mutations",
        "trajectory_followups",
        "nti_analyst_feedback",
        "prompt_framing_hints",
    ]
    required_tenant_views = ["activity_stream"]

    missing = []
    for table_name in required_tenant_tables + required_tenant_views:
        if not _table_exists(active_cursor, table_name):
            missing.append(f"{table_name}.tenant_id")
            continue
        if not _table_has_column(active_cursor, table_name, "tenant_id"):
            missing.append(f"{table_name}.tenant_id")

    if missing:
        raise RuntimeError(
            "Multi-tenant mode requires tenant-aware schema objects; missing: "
            + ", ".join(sorted(missing))
        )


def insert_legacy_narrative(source, content, author, url):
    active_conn = get_connection()
    active_cursor = active_conn.cursor()
    insert_sql = "INSERT INTO narratives (source, content, author, url) VALUES (?, ?, ?, ?)"
    if is_postgres():
        insert_sql += " RETURNING id"
    execute(
        active_cursor,
        insert_sql,
        (source, content, author, url)
    )
    if is_postgres():
        legacy_narrative_id = scalar(active_cursor.fetchone(), "id")
    else:
        legacy_narrative_id = active_cursor.lastrowid
    row = execute(
        active_cursor,
        "SELECT created_at FROM narratives WHERE id = ?",
        (legacy_narrative_id,),
    ).fetchone()
    created_at = scalar(row, "created_at") if row else datetime.now(timezone.utc).isoformat()

    event = normalize_event(
        platform="legacy",
        source=source,
        community="legacy_import",
        author=author,
        title=None,
        content=content,
        url=url,
        created_at=created_at,
        metadata={
            "migrated_from": "narratives",
            "legacy_narrative_id": legacy_narrative_id,
        },
    )
    event["legacy_narrative_id"] = legacy_narrative_id

    insert_event(event)


def insert_narrative(source, content, author, url):
    # Compatibility wrapper for older code paths.
    insert_legacy_narrative(source, content, author, url)


def _normalize_created_at(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def validate_event(event):
    return EventRecord.model_validate(event)


def insert_event(event):
    active_conn = get_connection()
    active_cursor = active_conn.cursor()
    validated_event = validate_event(event)
    metadata = dict(validated_event.metadata or {})
    has_tenant_column = _table_has_column(active_cursor, "narrative_events", "tenant_id")

    insert_sql = """
    INSERT INTO narrative_events
    (
        event_id,
        fingerprint,
        legacy_narrative_id,
        platform,
        source,
        community,
        author,
        title,
        content,
        url,
        created_at,
        language,
        analysis,
        metadata{tenant_column}
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?{tenant_placeholder})
    """
    tenant_column = ",\n        tenant_id" if has_tenant_column else ""
    tenant_placeholder = ", ?" if has_tenant_column else ""
    insert_sql = insert_sql.format(
        tenant_column=tenant_column,
        tenant_placeholder=tenant_placeholder,
    )
    if is_postgres():
        insert_sql += " ON CONFLICT (event_id) DO NOTHING"
    else:
        insert_sql = insert_sql.replace("INSERT INTO", "INSERT OR IGNORE INTO", 1)

    execute(
        active_cursor,
        insert_sql,
        (
            validated_event.event_id,
            validated_event.fingerprint,
            validated_event.legacy_narrative_id,
            validated_event.platform,
            validated_event.source,
            validated_event.community,
            validated_event.author,
            validated_event.title,
            validated_event.content,
            validated_event.url,
            _normalize_created_at(validated_event.created_at),
            validated_event.language,
            validated_event.analysis,
            json.dumps(metadata),
            *(([get_tenant_id()]) if has_tenant_column else []),
        )
    )

    active_conn.commit()


def update_legacy_narrative_analysis(narrative_id, analysis):
    active_conn = get_connection()
    active_cursor = active_conn.cursor()
    execute(
        active_cursor,
        "UPDATE narratives SET analysis=? WHERE id=?",
        (analysis, narrative_id),
    )
    active_conn.commit()


def update_narrative_analysis(narrative_id, analysis):
    # Compatibility wrapper for older code paths.
    update_legacy_narrative_analysis(narrative_id, analysis)


def update_event_analysis(event_id, analysis):
    active_conn = get_connection()
    active_cursor = active_conn.cursor()
    execute(
        active_cursor,
        "UPDATE narrative_events SET analysis=? WHERE event_id=?",
        (analysis, event_id),
    )
    active_conn.commit()
