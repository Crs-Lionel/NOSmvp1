from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from app.services.logger import get_logger

logger = get_logger("dashboard_common")

TIER_COLORS = {
    "CRITICAL": "#dc2626",
    "HIGH":     "#ea580c",
    "MEDIUM":   "#ca8a04",
    "LOW":      "#16a34a",
}
TIER_LABELS = {
    "CRITICAL": "[CRITICAL]",
    "HIGH":     "[HIGH]",
    "MEDIUM":   "[MEDIUM]",
    "LOW":      "[LOW]",
}
WORKFLOW_STAGES = [
    "Command",
    "Investigate",
    "Respond",
    "Measure",
    "System Console",
]
IST = ZoneInfo("Asia/Kolkata")


def _strip_code_fences(raw_text):
    return re.sub(r"```(?:json)?|```", "", str(raw_text or ""), flags=re.IGNORECASE).strip()


def _looks_like_json_blob(value):
    text = _strip_code_fences(value)
    return text.startswith("{") or text.startswith("[")


def parse_label_json(raw_label):
    if not raw_label:
        return {}
    if isinstance(raw_label, dict):
        return raw_label
    try:
        cleaned = _strip_code_fences(raw_label)
        return json.loads(cleaned)
    except Exception:
        try:
            cleaned = _strip_code_fences(raw_label)
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                return json.loads(cleaned[start : end + 1])
        except Exception:
            return {}
    return {}


def resolve_narrative_title(narrative, fallback=None):
    if not narrative:
        return fallback or "Narrative"
    parsed = narrative.get("parsed_label") if isinstance(narrative.get("parsed_label"), dict) else parse_label_json(narrative.get("label"))
    title = (
        parsed.get("narrative_title")
        or parsed.get("title")
        or (
            None
            if _looks_like_json_blob(narrative.get("narrative_title"))
            else narrative.get("narrative_title")
        )
        or (
            None
            if _looks_like_json_blob(narrative.get("label"))
            else str(narrative.get("label") or "").splitlines()[0].strip()
        )
        or fallback
        or f"Narrative {narrative.get('id')}"
    )
    return str(title).strip()


def resolve_narrative_description(narrative):
    if not narrative:
        return ""
    parsed = narrative.get("parsed_label") if isinstance(narrative.get("parsed_label"), dict) else parse_label_json(narrative.get("label"))
    return str(
        parsed.get("narrative_description")
        or narrative.get("narrative_description")
        or ""
    ).strip()


def narrative_option_label(narrative, *, max_len=70):
    title = resolve_narrative_title(narrative, fallback="Narrative")
    title = title[:max_len]
    return f"[{narrative.get('risk_level', '?')}] {title} (ID {narrative.get('id')})"


def format_datetime_ist(ts_value, fmt="%d %B %Y | %H:%M IST"):
    if not ts_value:
        return "Unknown"
    try:
        if isinstance(ts_value, str):
            ts_value = datetime.fromisoformat(ts_value.replace("Z", "+00:00"))
        if ts_value.tzinfo is None:
            ts_value = ts_value.replace(tzinfo=timezone.utc)
        return ts_value.astimezone(IST).strftime(fmt)
    except Exception:
        return str(ts_value)


def build_narrative_lookup(narratives):
    lookup = {}
    for narrative in narratives or []:
        nid = narrative.get("id")
        if nid is None:
            continue
        parsed = parse_label_json(narrative.get("label"))
        entry = dict(narrative)
        entry["parsed_label"] = parsed
        entry["narrative_title"] = (
            narrative.get("narrative_title")
            or parsed.get("narrative_title")
            or f"Narrative {nid}"
        )
        lookup[str(nid)] = entry
    return lookup


def recommended_action_for_narrative(narrative, pending_by_narrative, deployment_rows):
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


def classification_color(label):
    return {
        "Act Now": "#dc2626",
        "Awaiting Approval": "#eab308",
        "Measure": "#0ea5e9",
        "Monitor": "#16a34a",
    }.get(label, "#6b7280")


def format_freshness(ts_value):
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


def age_minutes(ts_value):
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


def render_data_status(*, freshness=None, confidence=None, completeness=None, label="Data status"):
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


def render_empty_state(message, *, last_update=None, next_action=None, severity="info"):
    if severity == "warning":
        st.warning(message)
    elif severity == "error":
        st.error(message)
    else:
        st.info(message)
    if last_update is not None:
        st.caption(f"Last update: {format_freshness(last_update)}")
    if next_action:
        st.caption(f"Suggested next action: {next_action}")


def selected_narrative_source_summary(narrative, activity_df):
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


def focus_narrative(narrative_id, *, stage=None):
    st.session_state.selected_narrative_id = narrative_id
    st.query_params["narrative"] = str(narrative_id)
    if stage in WORKFLOW_STAGES:
        st.session_state.active_workflow_stage = stage
        st.query_params["view"] = stage
    st.cache_data.clear()
    st.rerun()


def track_view(view_name):
    stats = st.session_state.setdefault("workflow_view_counts", {})
    stats[view_name] = stats.get(view_name, 0) + 1


def asset_quality_label(score):
    if score is None:
        return "Unknown"
    try:
        score = float(score)
    except Exception:
        return "Unknown"
    if score >= 0.85:
        return "Strong"
    if score >= 0.70:
        return "Good"
    if score >= 0.55:
        return "Needs Review"
    return "Weak"


def channel_fit_guidance(format_type):
    try:
        from app.services.channel_fit import get_channel_fit

        return str(get_channel_fit(format_type).get("guidance"))
    except Exception:
        return "Review for channel fit before approval."


def normalize_deployment_status(raw_status):
    status = str(raw_status or "").strip().lower()
    if status in {"sent", "success", "logged"}:
        return "delivered"
    if status in {"failed", "error"}:
        return "failed"
    if status.startswith("evaluated:"):
        return "measured"
    if "dead" in status:
        return "dead_letter"
    if status in {"pending", "queued"}:
        return "pending"
    return status or "unknown"


def approval_recommendation(format_row):
    risk = str(format_row.get("risk_level", "LOW")).upper()
    score = float(format_row.get("quality_score") or 0)
    fmt = str(format_row.get("format_type", "unknown"))
    if score >= 0.8 and risk in {"CRITICAL", "HIGH"}:
        return "Approve", "High-priority narrative with strong asset quality."
    if score < 0.55:
        return "Edit", "Asset quality is weak and should be revised before use."
    if fmt in {"image_prompt", "audio_script", "video_script"}:
        return "Review Carefully", "Multi-step asset types need format and execution validation before approval."
    return "Review", "Validate facts and tone, then approve or request edits."


def resolve_active_stage(default_stage="Command"):
    query_stage = st.query_params.get("view")
    if query_stage in WORKFLOW_STAGES:
        st.session_state.active_workflow_stage = query_stage
    elif "active_workflow_stage" not in st.session_state:
        st.session_state.active_workflow_stage = default_stage

    active_stage = st.radio(
        "Workflow Stage",
        WORKFLOW_STAGES,
        index=WORKFLOW_STAGES.index(
            st.session_state.get("active_workflow_stage", default_stage)
            if st.session_state.get("active_workflow_stage", default_stage) in WORKFLOW_STAGES
            else default_stage
        ),
        horizontal=True,
        label_visibility="collapsed",
        key="workflow_stage_selector",
    )
    st.session_state.active_workflow_stage = active_stage
    st.query_params["view"] = active_stage
    return active_stage


def navigate_to_stage(stage):
    if stage not in WORKFLOW_STAGES:
        return
    st.session_state.active_workflow_stage = stage
    st.query_params["view"] = stage
    st.rerun()


def stage_for_recommendation(classification):
    return {
        "Act Now": "Investigate",
        "Awaiting Approval": "Respond",
        "Measure": "Measure",
        "Monitor": "Investigate",
    }.get(classification, "Investigate")


def render_operator_breadcrumbs(*, operator_mode, active_stage, selected_narrative=None, presentation_mode=False):
    narrative_label = (
        selected_narrative.get("narrative_title")
        if selected_narrative else
        "No narrative selected"
    )
    display_mode = f"{operator_mode}{' Demo' if presentation_mode else ''}"
    st.caption(
        f"{display_mode} / {active_stage} / {narrative_label}"
    )


def render_next_step_shortcuts(*, active_stage, selected_narrative, pending_by_narrative, recent_deployments):
    if not selected_narrative:
        return
    classification, recommendation = recommended_action_for_narrative(
        selected_narrative,
        pending_by_narrative,
        recent_deployments,
    )
    target_stage = stage_for_recommendation(classification)
    st.markdown("**Next Step Shortcuts**")
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button(
            f"Open {target_stage}",
            key=f"next_step_primary_{active_stage}_{selected_narrative.get('id')}",
            use_container_width=True,
        ):
            navigate_to_stage(target_stage)
    with c2:
        if active_stage != "Command" and st.button(
            "Back to Command",
            key=f"next_step_command_{active_stage}_{selected_narrative.get('id')}",
            use_container_width=True,
        ):
            navigate_to_stage("Command")
    with c3:
        if classification != "Measure" and st.button(
            "Open Measure",
            key=f"next_step_measure_{active_stage}_{selected_narrative.get('id')}",
            use_container_width=True,
        ):
            navigate_to_stage("Measure")
    st.caption(
        f"Recommended state: {classification}. {recommendation}"
    )
