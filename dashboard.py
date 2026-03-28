import sys
import os
import re
import json
sys.path.append(os.path.abspath("."))

import streamlit as st
import pandas as pd

from datetime import datetime, timezone

from app.config.settings import get_settings
from app.services.alerting import get_alert_summary
from app.services.auth import bind_dashboard_tenant, require_dashboard_access
from app.services.tenant_context import tenant_clause
from app.storage.sql_backend import execute, is_postgres
from app.services.logger import get_logger
from app.services.monitoring import build_monitoring_snapshot
from app.storage.database import get_connection
from app.storage.metrics_repository import get_source_breakdown, get_system_metrics
from app.storage.narrative_repository import get_activity_frame
from app.storage.run_history_repository import get_recent_collector_runs, get_recent_failures, get_run_summary
from app.storage.worker_state_repository import get_worker_state
from app.intelligence.nti import list_nti_scores
from app.dashboard import common as dashboard_common
from app.dashboard import data as dashboard_data
from app.dashboard import state as dashboard_state
from app.dashboard.views import command as command_view
from app.dashboard.views import investigate as investigate_view
from app.dashboard.views import measure as measure_view
from app.dashboard.views import respond as respond_view
from app.dashboard.views import system as system_view

# Tier colours shared across all tabs
_TIER_COLORS = {
    "CRITICAL": "#dc2626",
    "HIGH":     "#ea580c",
    "MEDIUM":   "#ca8a04",
    "LOW":      "#16a34a",
}
_TIER_LABELS = {
    "CRITICAL": "[CRITICAL]",
    "HIGH":     "[HIGH]",
    "MEDIUM":   "[MEDIUM]",
    "LOW":      "[LOW]",
}


# ══════════════════════════════════════════════════════════════════════════════
# ============================================================================
# CACHED DATA LOADERS
# ============================================================================
# ══════════════════════════════════════════════════════════════════════════════

@st.cache_data(ttl=300)
def _load_activity_frame(limit: int = 200):
    return get_activity_frame(limit=limit)

@st.cache_data(ttl=300)
def _load_metrics():
    return get_system_metrics()

@st.cache_data(ttl=300)
def _load_run_summary():
    return get_run_summary(hours=24)

@st.cache_data(ttl=300)
def _load_alerts():
    return get_alert_summary()

@st.cache_data(ttl=300)
def _load_monitoring():
    return build_monitoring_snapshot()

@st.cache_data(ttl=300)
def _load_nti_scores(limit: int = 100):
    return list_nti_scores(limit=limit)

@st.cache_data(ttl=300)
def _load_stored_narratives(limit: int = 20):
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
                _parsed = _parse_label_json(d.get("label"))
                d["parsed_label"] = _parsed
                d["narrative_title"] = (
                    _parsed.get("narrative_title")
                    or f"Narrative {d.get('id')}"
                )
                d["narrative_description"] = _parsed.get("narrative_description")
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


def _parse_label_json(raw_label):
    if not raw_label:
        return {}
    if isinstance(raw_label, dict):
        return raw_label
    try:
        cleaned = re.sub(r"```(?:json)?|```", "", str(raw_label)).strip()
        return json.loads(cleaned)
    except Exception:
        return {}


def _build_narrative_lookup(narratives):
    lookup = {}
    for narrative in narratives or []:
        nid = narrative.get("id")
        if nid is None:
            continue
        parsed = _parse_label_json(narrative.get("label"))
        entry = dict(narrative)
        entry["parsed_label"] = parsed
        entry["narrative_title"] = (
            narrative.get("narrative_title")
            or parsed.get("narrative_title")
            or f"Narrative {nid}"
        )
        lookup[str(nid)] = entry
    return lookup


def _recommended_action_for_narrative(narrative, pending_by_narrative, deployment_rows):
    risk = str(narrative.get("risk_level") or "LOW").upper()
    nti_score = float(narrative.get("nti_score") or 0)
    narrative_id = narrative.get("id")
    pending_count = pending_by_narrative.get(narrative_id, 0)
    deployment_count = sum(
        1 for row in deployment_rows
        if str(row.get("narrative_id")) == str(narrative_id)
        and str(row.get("deployment_status", "")).lower() in {"sent", "logged", "success"}
    )

    if pending_count > 0:
        return "Awaiting Approval", "Review generated assets and approve the best format."
    if deployment_count > 0:
        return "Measure", "Review post-deployment NTI and effectiveness before taking further action."
    if risk in ("CRITICAL", "HIGH") or nti_score >= 55:
        return "Act Now", "Investigate immediately and move this narrative into response review."
    return "Monitor", "Keep under observation and wait for stronger evidence or higher velocity."


def _format_freshness(ts_value):
    if not ts_value:
        return "unknown"
    try:
        if isinstance(ts_value, str):
            ts_value = datetime.fromisoformat(ts_value.replace("Z", "+00:00"))
        if ts_value.tzinfo is None:
            ts_value = ts_value.replace(tzinfo=timezone.utc)
        age_minutes = int((datetime.now(timezone.utc) - ts_value).total_seconds() / 60)
        if age_minutes < 1:
            return "just now"
        if age_minutes < 60:
            return f"{age_minutes}m ago"
        age_hours = age_minutes // 60
        if age_hours < 24:
            return f"{age_hours}h ago"
        return f"{age_hours // 24}d ago"
    except Exception:
        return str(ts_value)[:19]


def _age_minutes(ts_value):
    if not ts_value:
        return None
    try:
        if isinstance(ts_value, str):
            ts_value = datetime.fromisoformat(ts_value.replace("Z", "+00:00"))
        if ts_value.tzinfo is None:
            ts_value = ts_value.replace(tzinfo=timezone.utc)
        return int((datetime.now(timezone.utc) - ts_value).total_seconds() / 60)
    except Exception:
        return None


def _render_data_status(*, freshness=None, confidence=None, completeness=None, label="Data status"):
    parts = []
    if freshness is not None:
        parts.append(f"Freshness: {freshness}")
    if confidence is not None:
        try:
            parts.append(f"Confidence: {float(confidence):.0%}")
        except Exception:
            parts.append(f"Confidence: {confidence}")
    if completeness is not None:
        try:
            parts.append(f"Completeness: {float(completeness):.0%}")
        except Exception:
            parts.append(f"Completeness: {completeness}")
    if parts:
        st.caption(f"{label} | " + " | ".join(parts))


def _render_empty_state(message, *, last_update=None, next_action=None, severity="info"):
    if severity == "warning":
        st.warning(message)
    elif severity == "error":
        st.error(message)
    else:
        st.info(message)
    if last_update is not None:
        st.caption(f"Last update: {_format_freshness(last_update)}")
    if next_action:
        st.caption(f"Suggested next action: {next_action}")


def _selected_narrative_source_summary(narrative, activity_df):
    if not narrative or activity_df is None or activity_df.empty:
        return {"sources": [], "platforms": [], "matched_rows": 0, "completeness": 0.0}

    try:
        posts = json.loads(narrative.get("posts_json") or "[]")
    except Exception:
        posts = []
    if not posts:
        return {"sources": [], "platforms": [], "matched_rows": 0, "completeness": 0.0}

    matched_rows = []
    for post in posts[:20]:
        post = str(post).strip()
        if not post:
            continue
        post_short = post[:120]
        for _, row in activity_df.iterrows():
            title = str(row.get("title", "") or "")
            content = str(row.get("content", "") or "")
            if post_short and (post_short in content or post_short in title):
                matched_rows.append(row)
                break

    matched_count = len(matched_rows)
    if matched_count == 0:
        return {"sources": [], "platforms": [], "matched_rows": 0, "completeness": 0.0}

    matched_df = pd.DataFrame(matched_rows)
    source_counts = (
        matched_df["source"].value_counts().head(8).to_dict()
        if "source" in matched_df.columns else {}
    )
    platform_counts = (
        matched_df["platform"].value_counts().head(8).to_dict()
        if "platform" in matched_df.columns else {}
    )
    completeness = min(1.0, matched_count / max(1, len(posts)))
    return {
        "sources": source_counts,
        "platforms": platform_counts,
        "matched_rows": matched_count,
        "completeness": completeness,
    }


def _focus_narrative(narrative_id):
    st.session_state.selected_narrative_id = narrative_id
    st.cache_data.clear()
    st.rerun()


def _track_view(view_name):
    stats = st.session_state.setdefault("workflow_view_counts", {})
    stats[view_name] = stats.get(view_name, 0) + 1


@st.cache_data(ttl=60)
def _load_pipeline_last_run():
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
def _load_actor_registry(limit: int = 50):
    try:
        from app.intelligence.actor_registry import get_high_risk_actors
        return get_high_risk_actors(min_tier="LOW", limit=limit)
    except Exception:
        return []

@st.cache_data(ttl=60)
def _load_lifecycle_distribution():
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
def _load_approval_queue(limit: int = 20):
    try:
        from app.services.approval_queue import get_pending_approvals, get_approval_stats
        return get_pending_approvals(limit=limit), get_approval_stats()
    except Exception:
        return [], {}

@st.cache_data(ttl=60)
def _load_deployment_channels():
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
def _load_recent_deployments(limit: int = 20):
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder="%s" if is_postgres() else "?")
            rows = execute(
                conn,
                f"SELECT narrative_id, channel, deployment_status, "
                f"reach_estimate, retry_count, deployed_at, post_url "
                f"FROM response_deployments WHERE {t_clause} "
                f"ORDER BY created_at DESC LIMIT {'%s' if is_postgres() else '?'}",
                (*t_params, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            return_connection(conn)
    except Exception:
        return []

@st.cache_data(ttl=60)
def _load_roi_metrics():
    try:
        from app.services.roi_metrics import get_latest_roi, get_roi_trend
        return get_latest_roi(), get_roi_trend(limit=30)
    except Exception:
        return None, []


@st.cache_data(ttl=60)
def _load_action_effectiveness_summary():
    try:
        from app.ontology.graph import get_action_effectiveness
        from app.storage.database import get_cursor as _gc
        with _gc() as _cur:
            return get_action_effectiveness(_cur, days=30)
    except Exception:
        return {}

@st.cache_data(ttl=60)
def _load_narrative_trajectories():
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
def _load_narrative_memory():
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            rows = execute(
                conn,
                "SELECT * FROM narrative_memory ORDER BY last_seen DESC LIMIT ?",
                (50,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            return_connection(conn)
    except Exception:
        return []

@st.cache_data(ttl=60)
def _load_multi_source_events(limit: int = 50):
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder="%s" if is_postgres() else "?")
            rows = execute(
                conn,
                f"SELECT platform, source, author, title, created_at "
                f"FROM narrative_events WHERE {t_clause} "
                f"ORDER BY created_at DESC LIMIT {'%s' if is_postgres() else '?'}",
                (*t_params, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            return_connection(conn)
    except Exception:
        return []


logger = get_logger("dashboard")

# Shared dashboard package aliases for the remaining command-side flow.
# This compatibility layer can be reduced further in a future cleanup pass.
_TIER_COLORS = dashboard_common.TIER_COLORS
_TIER_LABELS = dashboard_common.TIER_LABELS

_load_activity_frame = dashboard_data.load_activity_frame
_load_metrics = dashboard_data.load_metrics
_load_run_summary = dashboard_data.load_run_summary
_load_alerts = dashboard_data.load_alerts
_load_monitoring = dashboard_data.load_monitoring
_load_nti_scores = dashboard_data.load_nti_scores
_load_stored_narratives = dashboard_data.load_stored_narratives
_load_pipeline_last_run = dashboard_data.load_pipeline_last_run
_load_approval_queue = dashboard_data.load_approval_queue
_load_recent_deployments = dashboard_data.load_recent_deployments
_load_action_effectiveness_summary = dashboard_data.load_action_effectiveness_summary

_build_narrative_lookup = dashboard_common.build_narrative_lookup
_recommended_action_for_narrative = dashboard_common.recommended_action_for_narrative
_format_freshness = dashboard_common.format_freshness
_render_data_status = dashboard_common.render_data_status
_focus_narrative = dashboard_common.focus_narrative
_track_view = dashboard_common.track_view

# ══════════════════════════════════════════════════════════════════════════════
# PAGE CONFIG
# ══════════════════════════════════════════════════════════════════════════════

st.set_page_config(
    page_title="Narrative Intelligence Control Panel",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Mobile-responsive CSS
try:
    import pathlib as _pathlib
    _mobile_css_path = _pathlib.Path(__file__).parent / "app" / "assets" / "mobile.css"
    if _mobile_css_path.exists():
        _mobile_css = _mobile_css_path.read_text(encoding="utf-8")
        # Strip block comments - Streamlit's markdown renderer treats leading *
        # inside /* ... */ as bullet points, rendering them as visible text.
        _mobile_css_clean = re.sub(r"/\*.*?\*/", "", _mobile_css, flags=re.DOTALL)
        st.markdown(f"<style>{_mobile_css_clean}</style>", unsafe_allow_html=True)
except Exception:
    pass

# TOTP / MFA login guard
try:
    from app.services.totp_auth import require_totp_login as _require_totp
    if not _require_totp():
        st.stop()
except Exception:
    pass

require_dashboard_access(st)
bind_dashboard_tenant(st)

# ══════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ══════════════════════════════════════════════════════════════════════════════

settings = get_settings()
dashboard_state.render_sidebar_shell(settings)


st.title("Narrative Intelligence Control Panel")

# ══════════════════════════════════════════════════════════════════════════════
# DATA LOAD (all cached)
# ══════════════════════════════════════════════════════════════════════════════

conn               = get_connection()
df, _              = _load_activity_frame(limit=200)
metrics            = _load_metrics()
run_summary        = _load_run_summary()
alerts             = _load_alerts()
monitoring_snap    = _load_monitoring()
_nti_all           = _load_nti_scores(limit=100)
_stored_narratives = _load_stored_narratives(limit=20)
source_breakdown   = get_source_breakdown(limit=10)
_approval_items, _approval_stats = _load_approval_queue(limit=50)
_recent_deployments = _load_recent_deployments(limit=50)
_narrative_lookup = _build_narrative_lookup(_stored_narratives)
_action_effectiveness_summary = _load_action_effectiveness_summary()
_pending_by_narrative = dashboard_state.build_pending_by_narrative(_approval_items)

_selected_narrative_id, _selected_narrative = dashboard_state.resolve_selected_narrative(
    _stored_narratives,
    _narrative_lookup,
)

# ══════════════════════════════════════════════════════════════════════════════
# WORKFLOW NAVIGATION
# ══════════════════════════════════════════════════════════════════════════════

operator_mode, presentation_mode, presentation_storyboard = dashboard_state.resolve_dashboard_modes()
_storyboard_stage = {
    "Command story": "Command",
    "Investigation story": "Investigate",
    "Response story": "Respond",
    "Outcome story": "Measure",
    "System story": "System Console",
}.get(presentation_storyboard)
_default_stage = _storyboard_stage or ("System Console" if operator_mode == "Admin" else "Command")
_active_stage = dashboard_common.resolve_active_stage(default_stage=_default_stage)
dashboard_common.render_operator_breadcrumbs(
    operator_mode=operator_mode,
    active_stage=_active_stage,
    selected_narrative=_selected_narrative,
    presentation_mode=presentation_mode,
)
dashboard_common.render_next_step_shortcuts(
    active_stage=_active_stage,
    selected_narrative=_selected_narrative,
    pending_by_narrative=_pending_by_narrative,
    recent_deployments=_recent_deployments,
)
st.divider()


# ══════════════════════════════════════════════════════════════════════════════
# TAB — SITREP
# ══════════════════════════════════════════════════════════════════════════════

if _active_stage == "Command":
    _track_view("Command")
    if presentation_mode:
        st.info(
            f"Presentation mode is active. Demo storyboard: {presentation_storyboard}. "
            "The dashboard is favoring summary-first review for cleaner demos and screenshots."
        )
    if _selected_narrative:
        _selected_cls, _selected_next_step = _recommended_action_for_narrative(
            _selected_narrative, _pending_by_narrative, _recent_deployments
        )
        _sx1, _sx2, _sx3, _sx4 = st.columns(4)
        _sx1.metric("Focus Narrative", _selected_narrative.get("id"))
        _sx2.metric("Recommended State", _selected_cls)
        _sx3.metric("Pending Reviews", _pending_by_narrative.get(_selected_narrative.get("id"), 0))
        _sx4.metric("Underperforming", _action_effectiveness_summary.get("ineffective", 0))
        st.caption(
            f"Command summary: focus on {_selected_narrative.get('narrative_title')} and move next to {_selected_next_step}."
        )
    st.caption("Stage 1 of 4 — Detect. Use this view to decide what needs attention now.")

    # Alert banners
    command_view.render_alert_banners(alerts=alerts)
    _last_run_status = _load_pipeline_last_run()
    _last_run_age = _age_minutes(_last_run_status.get("started_at")) if _last_run_status else None
    # Alerts render through the modular command view renderer above.
    if _last_run_age is None:
        st.warning("Pipeline freshness is unknown. No recent run metadata is available, so treat command decisions cautiously.")
    elif _last_run_age > 60:
        st.warning(
            f"Pipeline data may be stale. Last observed run started {_last_run_age} minutes ago."
        )
    elif _last_run_age > 30:
        st.info(
            f"Pipeline is aging. Last observed run started {_last_run_age} minutes ago."
        )
    # KPI row
    st.subheader("Pipeline Health")
    _k1, _k2, _k3, _k4, _k5, _k6 = st.columns(6)
    with _k1:
        st.metric("Events (DB)", metrics.get("event_rows", 0))
    with _k2:
        st.metric("Collector Runs (24h)", run_summary.get("total_runs", 0))
    with _k3:
        _fails = run_summary.get("failed_runs", 0)
        st.metric("Failures", _fails,
                  delta=f"-{_fails}" if _fails else None, delta_color="inverse")
    with _k4:
        _healthy  = monitoring_snap.get("workers", {}).get("healthy_workers", 0)
        _degraded = monitoring_snap.get("workers", {}).get("degraded_workers", 0)
        st.metric("Workers", _healthy,
                  delta=f"{_degraded} degraded" if _degraded else "all healthy",
                  delta_color="inverse" if _degraded else "off")
    with _k5:
        _crit_cnt = monitoring_snap.get("nti", {}).get("tiers", {}).get("CRITICAL", 0)
        st.metric("CRITICAL Narratives", _crit_cnt,
                  delta="ACTION REQUIRED" if _crit_cnt else None,
                  delta_color="inverse")
    with _k6:
        _last_run = _last_run_status
        if _last_run and _last_run.get("started_at"):
            try:
                _started = _last_run["started_at"]
                if isinstance(_started, str):
                    _started = datetime.fromisoformat(_started.replace("Z", "+00:00"))
                if _started.tzinfo is None:
                    _started = _started.replace(tzinfo=timezone.utc)
                _age_min = int((datetime.now(timezone.utc) - _started).total_seconds() / 60)
                st.metric("Last Run", f"{_age_min}m ago")
            except Exception:
                st.metric("Last Run", str(_last_run.get("started_at", "?"))[:16])
        else:
            st.metric("Last Run", "never")

    st.subheader("Decision Queue")
    _dq1, _dq2, _dq3, _dq4, _dq5, _dq6 = st.columns(6)
    _act_now_count = 0
    _monitor_count = 0
    _measure_count = 0
    for _n in _stored_narratives:
        _cls, _ = _recommended_action_for_narrative(
            _n, _pending_by_narrative, _recent_deployments
        )
        if _cls == "Act Now":
            _act_now_count += 1
        elif _cls == "Awaiting Approval":
            continue
        elif _cls == "Measure":
            _measure_count += 1
        else:
            _monitor_count += 1
    _dq1.metric("Act Now", _act_now_count)
    _dq2.metric("Awaiting Approval", _approval_stats.get("PENDING", 0))
    _dq3.metric("Monitor", _monitor_count)
    _dq4.metric("Deployed Today", sum(
        1 for _d in _recent_deployments
        if str(_d.get("deployed_at", ""))[:10] == datetime.now(timezone.utc).date().isoformat()
    ))
    _dq5.metric("Measure", _measure_count)
    _dq6.metric("Underperforming", _action_effectiveness_summary.get("ineffective", 0))

    if _selected_narrative:
        _selected_cls, _selected_next_step = _recommended_action_for_narrative(
            _selected_narrative, _pending_by_narrative, _recent_deployments
        )
        _selected_label = _selected_narrative.get("parsed_label") or {}
        _risk_factors = _selected_label.get("risk_factors") or []
        _why_high_risk = (
            ", ".join(_risk_factors[:3])
            if _risk_factors else
            "High-risk classification is driven by NTI score, source spread, and actor/campaign signals."
        )
        st.info(
            f"Selected narrative: {_selected_narrative.get('narrative_title')} | "
            f"Recommended state: {_selected_cls} | Next step: {_selected_next_step}"
        )
        _cv1, _cv2, _cv3, _cv4 = st.columns(4)
        _cv1.metric("Narrative", _selected_narrative.get("id"))
        _cv2.metric("Risk", _selected_narrative.get("risk_level", "LOW"))
        _cv3.metric(
            "NTI",
            f"{float(_selected_narrative.get('nti_score') or 0):.1f}",
            delta=f"{float(_selected_narrative.get('confidence') or 0):.0%} confidence",
            delta_color="off",
        )
        _cv4.metric(
            "Pending Assets",
            _pending_by_narrative.get(_selected_narrative.get("id"), 0),
        )
        st.caption(f"Why this matters: {_why_high_risk}")
        _render_data_status(
            freshness=_format_freshness(_selected_narrative.get("created_at")),
            confidence=_selected_narrative.get("confidence"),
            completeness=1.0 if _selected_narrative.get("cluster_size") else 0.6,
            label="Selected narrative trust",
        )

    st.divider()

    command_view.render_top_threats(
        nti_all=_nti_all,
        stored_narratives=_stored_narratives,
        narrative_lookup=_narrative_lookup,
        pending_by_narrative=_pending_by_narrative,
        recent_deployments=_recent_deployments,
    )

if _active_stage == "Investigate":
    _track_view("Investigate")
    st.caption("Stage 2 of 4 - Investigate. Build a case file for one selected narrative before acting.")
    _investigate_case = investigate_view.render_case_file(
        selected_narrative=_selected_narrative,
        activity_df=df,
    )
    _selected_posts = _investigate_case["selected_posts"]
    _matched_event_rows = _investigate_case["matched_event_rows"]
    _source_summary = _investigate_case["source_summary"]
    st.divider()
    investigate_view.render_timeline_propagation_campaigns(
        stored_narratives=_stored_narratives,
        selected_narrative=_selected_narrative,
        activity_df=df,
    )
    if operator_mode != "Executive":
        st.divider()
        investigate_view.render_actors_and_networks(
            monitoring_snap=monitoring_snap,
            selected_narrative=_selected_narrative,
            selected_posts=_selected_posts,
        )
        st.divider()
        investigate_view.render_sources_and_memory(
            selected_narrative=_selected_narrative,
            activity_df=df,
            matched_event_rows=_matched_event_rows,
            selected_posts=_selected_posts,
            source_summary=_source_summary,
            source_breakdown_df=source_breakdown,
        )
    else:
        st.info("Executive mode is showing the core case file and timeline only. Switch to Analyst mode for deeper actor, source, and memory detail.")

if _active_stage == "Respond":
    _track_view("Respond")
    st.caption("Stage 3 of 4 - Respond. Review, approve, and deploy response assets with visible governance.")
    respond_view.render_workspace(
        selected_narrative=_selected_narrative,
        approval_items=_approval_items,
        recent_deployments=_recent_deployments,
    )
    st.divider()
    respond_view.render_approval_queue(
        selected_narrative=_selected_narrative,
        approval_items=_approval_items,
        approval_stats=_approval_stats,
    )
    st.divider()
    respond_view.render_deployment_status(
        selected_narrative=_selected_narrative,
        recent_deployments=_recent_deployments,
    )
    if operator_mode != "Executive":
        st.divider()
        respond_view.render_ab_testing(
            selected_narrative=_selected_narrative,
            stored_narratives=_stored_narratives,
        )

if _active_stage == "Measure":
    _track_view("Measure")
    st.caption("Stage 4 of 4 - Measure. Determine whether action changed the narrative and what to do next.")
    _selected_effectiveness = measure_view.render_outcome_review(
        selected_narrative=_selected_narrative,
        recent_deployments=_recent_deployments,
    )
    st.divider()
    measure_view.render_response_effectiveness(
        selected_effectiveness=_selected_effectiveness,
    )
    st.divider()
    measure_view.render_nti_and_trajectory(
        stored_narratives=_stored_narratives,
        selected_narrative=_selected_narrative,
    )
    if operator_mode != "Executive":
        st.divider()
        measure_view.render_roi_metrics()
        st.divider()
        measure_view.render_brief_export(
            selected_narrative=_selected_narrative,
            stored_narratives=_stored_narratives,
        )
        st.divider()
        measure_view.render_action_history(
            selected_narrative=_selected_narrative,
            stored_narratives=_stored_narratives,
        )
        if operator_mode == "Analyst":
            st.divider()
            measure_view.render_ontology_intelligence()

if _active_stage == "System Console":
    _track_view("System Console")
    if operator_mode != "Admin":
        st.info("System Console is available in read-only form outside Admin mode. Switch to Admin mode for the full operational surface.")

    system_view.render_system_metrics(
        metrics=metrics,
        run_summary=run_summary,
        table_exists_fn=dashboard_data.table_exists,
    )

    st.divider()

    _worker_state = get_worker_state()
    system_view.render_worker_state(
        monitoring_snap=monitoring_snap,
        metrics=metrics,
        worker_state_df=_worker_state,
    )

    st.divider()

    _rec_failures = get_recent_failures(limit=10)
    _rec_runs, _ = get_recent_collector_runs(limit=10)
    system_view.render_collector_run_history(
        recent_failures_df=_rec_failures,
        recent_runs_df=_rec_runs,
    )

    st.divider()

    system_view.render_source_volume_breakdown(source_breakdown_df=source_breakdown)

    st.divider()
    _runtime_capabilities = dashboard_data.load_runtime_capabilities()
    system_view.render_capability_scorecards(runtime_capabilities=_runtime_capabilities)

    st.divider()
    _trust_scorecards = dashboard_data.load_trust_scorecards()
    system_view.render_trust_scorecards(trust_scorecards=_trust_scorecards)

    if operator_mode == "Admin":
        st.divider()
        system_view.render_collector_chain_health()
        st.divider()
        system_view.render_environment_details(settings=settings)


