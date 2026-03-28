from __future__ import annotations

import time

import streamlit as st


def render_sidebar_shell(settings):
    with st.sidebar:
        st.header("Narrative OS")
        st.caption("Narrative Decision System")
        st.divider()

        refresh_interval = st.selectbox(
            "Auto-refresh", ["Off", "30s", "60s", "5m"], index=0
        )
        if refresh_interval != "Off":
            interval_map = {"30s": 30, "60s": 60, "5m": 300}
            secs = interval_map[refresh_interval]
            st.caption(f"Refreshing every {refresh_interval}")
            time.sleep(secs)
            st.rerun()

        if st.button("Refresh Now", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

        st.divider()
        st.caption(
            f"Env: `{settings.app_env}` | DB: `{settings.database_backend}` | "
            f"Queue: `{settings.queue_backend}`"
        )
        st.caption("Narrative-OS v1.0")


def resolve_dashboard_modes():
    with st.sidebar:
        st.divider()
        st.caption("Presentation")
        operator_mode = st.selectbox(
            "Operator mode",
            ["Analyst", "Executive", "Admin"],
            index=0,
            key="dashboard_operator_mode",
        )
        presentation_mode = st.toggle(
            "Presentation mode",
            value=False,
            key="dashboard_presentation_mode",
            help="Reduce visual noise for demos and screenshots.",
        )
        presentation_storyboard = "Live workflow"
        if presentation_mode:
            presentation_storyboard = st.selectbox(
                "Demo storyboard",
                [
                    "Live workflow",
                    "Command story",
                    "Investigation story",
                    "Response story",
                    "Outcome story",
                    "System story",
                ],
                key="dashboard_presentation_storyboard",
                help="Lock the dashboard to a cleaner demo path for presentations and screenshots.",
            )
    return operator_mode, presentation_mode, presentation_storyboard


def build_pending_by_narrative(approval_items):
    pending_by_narrative = {}
    for approval_row in approval_items:
        pending_nid = approval_row.get("narrative_id")
        if pending_nid is not None:
            pending_by_narrative[pending_nid] = pending_by_narrative.get(pending_nid, 0) + 1
    return pending_by_narrative


def resolve_selected_narrative(stored_narratives, narrative_lookup):
    selected_narrative_id = None
    if stored_narratives:
        query_selected = st.query_params.get("narrative")
        if query_selected:
            st.session_state.selected_narrative_id = query_selected
        elif "selected_narrative_id" not in st.session_state:
            st.session_state.selected_narrative_id = stored_narratives[0].get("id")

        narrative_options = {}
        for narrative in stored_narratives:
            narrative_name = narrative.get("narrative_title") or f"Narrative {narrative.get('id')}"
            option_label = (
                f"[{narrative.get('risk_level', 'LOW')}] {narrative_name} "
                f"(ID {narrative.get('id')})"
            )
            narrative_options[option_label] = narrative.get("id")

        with st.sidebar:
            st.divider()
            st.caption("Narrative Context")
            try:
                from app.services.mission_templates import get_mission_templates

                mission_templates = get_mission_templates().get("mission_templates", [])
            except Exception:
                mission_templates = []
            if mission_templates:
                preset_options = {
                    template["name"]: template["template_id"]
                    for template in mission_templates
                }
                selected_preset = st.selectbox(
                    "Mission preset",
                    list(preset_options.keys()),
                    key="mission_preset_label",
                )
                st.caption(
                    f"Preset active: {preset_options[selected_preset]}"
                )
            selected_label = st.selectbox(
                "Selected narrative",
                list(narrative_options.keys()),
                index=max(
                    0,
                    next(
                        (
                            i for i, val in enumerate(narrative_options.values())
                            if str(val) == str(st.session_state.selected_narrative_id)
                        ),
                        0,
                    ),
                ),
                key="selected_narrative_label",
            )
            st.session_state.selected_narrative_id = narrative_options[selected_label]
            selected_narrative_id = st.session_state.selected_narrative_id
            st.query_params["narrative"] = str(selected_narrative_id)
            st.caption(f"Workspace bookmark token: ?narrative={selected_narrative_id}")
            quick1, quick2 = st.columns(2)
            with quick1:
                if st.button("Focus Highest Risk", use_container_width=True):
                    ranked = sorted(
                        stored_narratives,
                        key=lambda row: (
                            {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}.get(
                                str(row.get("risk_level", "LOW")).upper(),
                                4,
                            ),
                            -float(row.get("nti_score") or 0),
                        ),
                    )
                    if ranked:
                        st.session_state.selected_narrative_id = ranked[0].get("id")
                        st.query_params["narrative"] = str(ranked[0].get("id"))
                        st.rerun()
            with quick2:
                if st.button("Clear Focus", use_container_width=True):
                    st.session_state.selected_narrative_id = stored_narratives[0].get("id")
                    st.query_params["narrative"] = str(stored_narratives[0].get("id"))
                    st.rerun()
    else:
        with st.sidebar:
            st.divider()
            st.caption("Narrative Context")
            st.caption("No narratives available yet.")

    selected_narrative = narrative_lookup.get(str(selected_narrative_id or ""))
    return selected_narrative_id, selected_narrative
