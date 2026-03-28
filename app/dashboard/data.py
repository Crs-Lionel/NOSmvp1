from __future__ import annotations

import json

import streamlit as st

from app.dashboard import common as dashboard_common
from app.services.alerting import get_alert_summary
from app.storage.audit_repository import get_recent_audit_events
from app.services.monitoring import build_monitoring_snapshot
from app.services.tenant_context import tenant_clause
from app.services.runtime_capabilities import get_runtime_capabilities
from app.services.trust_scorecards import get_trust_scorecards
from app.storage.database import get_connection
from app.storage.dead_letter_repository import get_recent_dead_letters
from app.storage.metrics_repository import get_system_metrics
from app.storage.narrative_repository import get_activity_frame
from app.storage.run_history_repository import get_run_summary
from app.storage.sql_backend import execute, is_postgres
from app.intelligence.nti import list_nti_scores


@st.cache_data(ttl=300)
def load_activity_frame(limit: int = 200):
    return get_activity_frame(limit=limit)


@st.cache_data(ttl=300)
def load_metrics():
    return get_system_metrics()


@st.cache_data(ttl=300)
def load_run_summary():
    return get_run_summary(hours=24)


@st.cache_data(ttl=300)
def load_alerts():
    return get_alert_summary()


@st.cache_data(ttl=300)
def load_monitoring():
    return build_monitoring_snapshot()


@st.cache_data(ttl=120)
def load_runtime_capabilities():
    return get_runtime_capabilities()


@st.cache_data(ttl=120)
def load_trust_scorecards():
    return get_trust_scorecards()


@st.cache_data(ttl=300)
def load_nti_scores(limit: int = 100):
    return list_nti_scores(limit=limit)


@st.cache_data(ttl=300)
def load_stored_narratives(limit: int = 20):
    """Load pipeline-generated narrative records; avoids live LLM re-clustering."""
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            t_clause, t_params = tenant_clause("nr", placeholder="%s" if is_postgres() else "?")
            ns_clause, ns_params = tenant_clause("ns", placeholder="%s" if is_postgres() else "?")
            rows = execute(
                conn,
                f"""
                SELECT nr.id, nr.label, nr.risk_level, nr.velocity,
                       nr.posts_json, nr.created_at,
                       ns.nti_score, ns.tier, ns.confidence
                FROM generated_narratives nr
                LEFT JOIN nti_scores ns ON ns.narrative_id = CAST(nr.id AS TEXT) AND {ns_clause}
                WHERE {t_clause}
                ORDER BY nr.created_at DESC
                LIMIT {"%s" if is_postgres() else "?"}
                """,
                (*ns_params, *t_params, limit),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                parsed_label = dashboard_common.parse_label_json(d.get("label"))
                d["parsed_label"] = parsed_label
                d["narrative_title"] = dashboard_common.resolve_narrative_title(
                    d,
                    fallback=f"Narrative {d.get('id')}",
                )
                d["narrative_description"] = dashboard_common.resolve_narrative_description(d)
                try:
                    d["cluster_size"] = len(json.loads(d.get("posts_json") or "[]"))
                except Exception:
                    d["cluster_size"] = 0
                result.append(d)
            return result
        finally:
            return_connection(conn)
    except Exception:
        return []


@st.cache_data(ttl=300)
def table_exists(table_name: str) -> bool:
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,),
            ).fetchone()
            return bool(row)
        finally:
            conn.close()
    except Exception:
        return False


@st.cache_data(ttl=60)
def load_pipeline_last_run():
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            row = conn.execute(
                "SELECT collector_name, status, started_at, finished_at "
                "FROM collector_run_history ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None
        finally:
            return_connection(conn)
    except Exception:
        return None


@st.cache_data(ttl=60)
def load_actor_registry(limit: int = 50):
    try:
        from app.intelligence.actor_registry import get_high_risk_actors
        return get_high_risk_actors(min_tier="LOW", limit=limit)
    except Exception:
        return []


@st.cache_data(ttl=60)
def load_lifecycle_distribution():
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder="%s" if is_postgres() else "?")
            rows = execute(
                conn,
                f"SELECT lifecycle_state, COUNT(*) as cnt "
                f"FROM generated_narratives "
                f"WHERE lifecycle_state IS NOT NULL AND {t_clause} "
                f"GROUP BY lifecycle_state",
                t_params,
            ).fetchall()
            return {r[0]: r[1] for r in rows}
        finally:
            return_connection(conn)
    except Exception:
        return {}


@st.cache_data(ttl=30)
def load_approval_queue(limit: int = 20):
    try:
        from app.services.approval_queue import get_pending_approvals, get_approval_stats
        return get_pending_approvals(limit=limit), get_approval_stats()
    except Exception:
        return [], {}


@st.cache_data(ttl=60)
def load_deployment_channels():
    try:
        from app.deployment.deployment_engine import DeploymentEngine
        engine = DeploymentEngine()
        return [
            {
                "channel":        c.channel_id,
                "name":           c.channel_name,
                "ready":          c.can_publish(),
                "rate_limit_rpm": c.rate_limit_rpm,
            }
            for c in engine._channels
        ]
    except Exception:
        return []


@st.cache_data(ttl=60)
def load_recent_deployments(limit: int = 20):
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder="%s" if is_postgres() else "?")
            rows = execute(
                conn,
                f"SELECT narrative_id, channel, deployment_status, "
                f"reach_estimate, retry_count, deployed_at, post_url, "
                f"error_message, delivery_proof_json "
                f"FROM response_deployments WHERE {t_clause} "
                f"ORDER BY created_at DESC LIMIT {'%s' if is_postgres() else '?'}",
                (*t_params, limit),
            ).fetchall()
            result = []
            for row in rows:
                record = dict(row)
                try:
                    record["delivery_proof"] = json.loads(record.get("delivery_proof_json") or "{}")
                except Exception:
                    record["delivery_proof"] = {}
                record["normalized_status"] = dashboard_common.normalize_deployment_status(
                    record.get("deployment_status")
                )
                result.append(record)
            return result
        finally:
            return_connection(conn)
    except Exception:
        return []


@st.cache_data(ttl=60)
def load_recent_dead_letters(limit: int = 20):
    try:
        frame, _ = get_recent_dead_letters(limit=limit, offset=0)
        return frame.fillna("").to_dict(orient="records")
    except Exception:
        return []


@st.cache_data(ttl=60)
def load_recent_audit_events(limit: int = 20):
    try:
        frame, _ = get_recent_audit_events(limit=limit, offset=0)
        return frame.fillna("").to_dict(orient="records")
    except Exception:
        return []


@st.cache_data(ttl=60)
def load_roi_metrics():
    try:
        from app.services.roi_metrics import get_latest_roi, get_roi_trend
        return get_latest_roi(), get_roi_trend(limit=30)
    except Exception:
        return None, []


@st.cache_data(ttl=60)
def load_action_effectiveness_summary():
    try:
        from app.ontology.graph import get_action_effectiveness
        from app.storage.database import get_cursor as _gc
        with _gc() as _cur:
            return get_action_effectiveness(_cur, days=30)
    except Exception:
        return {}


@st.cache_data(ttl=60)
def load_narrative_trajectories():
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder="%s" if is_postgres() else "?")
            rows = execute(
                conn,
                f"SELECT narrative_id, snapshot_type, nti_score, nti_tier, "
                f"velocity, post_count, recorded_at "
                f"FROM narrative_trajectory WHERE {t_clause} "
                f"ORDER BY narrative_id, recorded_at ASC LIMIT 200",
                t_params,
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            return_connection(conn)
    except Exception:
        return []


@st.cache_data(ttl=120)
def load_narrative_memory():
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            rows = execute(
                conn,
                "SELECT * FROM narrative_memory ORDER BY last_seen DESC LIMIT ?",
                (50,),
            ).fetchall()
            result = []
            for row in rows:
                record = dict(row)
                parsed_label = dashboard_common.parse_label_json(record.get("label"))
                if parsed_label:
                    record["parsed_label"] = parsed_label
                record["narrative_title"] = dashboard_common.resolve_narrative_title(
                    record,
                    fallback=f"Narrative {record.get('narrative_id') or record.get('id') or ''}".strip(),
                )
                record["narrative_description"] = dashboard_common.resolve_narrative_description(record)
                result.append(record)
            return result
        finally:
            return_connection(conn)
    except Exception:
        return []


@st.cache_data(ttl=60)
def load_multi_source_events(limit: int = 50):
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            rows = execute(
                conn,
                """
                SELECT event_id, canonical_id, platform, source, created_at, title
                FROM narrative_events
                WHERE canonical_id IS NOT NULL
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            return_connection(conn)
    except Exception:
        return []
