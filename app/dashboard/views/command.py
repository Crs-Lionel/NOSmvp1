from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import streamlit as st

from app.intelligence.narrative_radar import detect_emerging_narratives
from app.response.counter_narrative import generate_response
from app.dashboard import common as dashboard_common
from app.dashboard import data as dashboard_data


def render(context: dict):
    metrics = context["metrics"]
    run_summary = context["run_summary"]
    alerts = context["alerts"]
    monitoring_snap = context["monitoring_snap"]
    nti_all = context["nti_all"]
    stored_narratives = context["stored_narratives"]
    approval_stats = context["approval_stats"]
    recent_deployments = context["recent_deployments"]
    narrative_lookup = context["narrative_lookup"]
    action_effectiveness_summary = context["action_effectiveness_summary"]
    pending_by_narrative = context["pending_by_narrative"]
    selected_narrative = context["selected_narrative"]
    operator_mode = context.get("operator_mode", "Analyst")
    presentation_mode = bool(context.get("presentation_mode", False))

    dashboard_common.track_view("Command")
    st.caption("Stage 1 of 4 - Detect. Use this view to decide what needs attention now.")

    critical_alerts = [a for a in alerts.get("alerts", []) if a.get("severity") == "critical"]
    warning_alerts = [a for a in alerts.get("alerts", []) if a.get("severity") == "warning"]
    last_run_status = dashboard_data.load_pipeline_last_run()
    last_run_age = (
        dashboard_common.age_minutes(last_run_status.get("started_at"))
        if last_run_status else None
    )

    for critical_alert in critical_alerts:
        st.error(critical_alert.get("message", "Critical alert"))
    for warning_alert in warning_alerts[:2]:
        st.warning(warning_alert.get("message", "Warning alert"))
    if last_run_age is not None and last_run_age > 60:
        st.info(f"Pipeline is aging. Last observed run started {last_run_age} minutes ago.")
    if not dashboard_data.table_exists("collector_run_history"):
        st.info(
            "Some operational support data is incomplete in this environment. "
            "Collector history panels may show degraded or partial information."
        )
    if selected_narrative:
        selected_cls, selected_next_step = dashboard_common.recommended_action_for_narrative(
            selected_narrative, pending_by_narrative, recent_deployments
        )
        sx1, sx2, sx3, sx4 = st.columns(4)
        sx1.metric("Focus Narrative", selected_narrative.get("id"))
        sx2.metric("Recommended State", selected_cls)
        sx3.metric("Pending Reviews", pending_by_narrative.get(selected_narrative.get("id"), 0))
        sx4.metric("Underperforming", action_effectiveness_summary.get("ineffective", 0))
        st.caption(
            "Command summary: "
            f"{selected_narrative.get('narrative_title')} is currently in `{selected_cls}` state. "
            f"Next best move: {selected_next_step}"
        )
        if presentation_mode:
            st.info("Presentation mode is active. This view is intentionally using a cleaner summary-first layout.")

    st.subheader("Pipeline Health")
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        st.metric("Events (DB)", metrics.get("event_rows", 0))
    with k2:
        st.metric("Collector Runs (24h)", run_summary.get("total_runs", 0))
    with k3:
        fails = run_summary.get("failed_runs", 0)
        st.metric("Failures", fails, delta=f"-{fails}" if fails else None, delta_color="inverse")
    with k4:
        healthy = monitoring_snap.get("workers", {}).get("healthy_workers", 0)
        degraded = monitoring_snap.get("workers", {}).get("degraded_workers", 0)
        st.metric(
            "Workers",
            healthy,
            delta=f"{degraded} degraded" if degraded else "all healthy",
            delta_color="inverse" if degraded else "off",
        )
    with k5:
        crit_cnt = monitoring_snap.get("nti", {}).get("tiers", {}).get("CRITICAL", 0)
        st.metric(
            "CRITICAL Narratives",
            crit_cnt,
            delta="ACTION REQUIRED" if crit_cnt else None,
            delta_color="inverse",
        )
    with k6:
        if last_run_status and last_run_status.get("started_at"):
            try:
                started = last_run_status["started_at"]
                if isinstance(started, str):
                    started = datetime.fromisoformat(started.replace("Z", "+00:00"))
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                age_min = int((datetime.now(timezone.utc) - started).total_seconds() / 60)
                st.metric("Last Run", f"{age_min}m ago")
            except Exception:
                st.metric("Last Run", str(last_run_status.get("started_at", "?"))[:16])
        else:
            st.metric("Last Run", "never")

    st.subheader("Decision Queue")
    dq1, dq2, dq3, dq4, dq5, dq6 = st.columns(6)
    act_now_count = 0
    monitor_count = 0
    measure_count = 0
    for narrative in stored_narratives:
        classification, _ = dashboard_common.recommended_action_for_narrative(
            narrative, pending_by_narrative, recent_deployments
        )
        if classification == "Act Now":
            act_now_count += 1
        elif classification == "Measure":
            measure_count += 1
        elif classification != "Awaiting Approval":
            monitor_count += 1
    dq1.metric("Act Now", act_now_count)
    dq2.metric("Awaiting Approval", approval_stats.get("PENDING", 0))
    dq3.metric("Monitor", monitor_count)
    dq4.metric(
        "Deployed Today",
        sum(
            1 for deployment in recent_deployments
            if str(deployment.get("deployed_at", ""))[:10] == datetime.now(timezone.utc).date().isoformat()
        ),
    )
    dq5.metric("Measure", measure_count)
    dq6.metric("Underperforming", action_effectiveness_summary.get("ineffective", 0))

    if selected_narrative:
        selected_cls, selected_next_step = dashboard_common.recommended_action_for_narrative(
            selected_narrative, pending_by_narrative, recent_deployments
        )
        try:
            from app.services.narrative_priority import get_priority_explanation

            priority_explanation = get_priority_explanation(selected_narrative.get("id"))
        except Exception:
            priority_explanation = {}
        selected_label = selected_narrative.get("parsed_label") or {}
        risk_factors = selected_label.get("risk_factors") or []
        why_high_risk = (
            ", ".join(risk_factors[:3])
            if risk_factors
            else "High-risk classification is driven by NTI score, source spread, and actor/campaign signals."
        )
        if priority_explanation.get("explanation"):
            why_high_risk = priority_explanation["explanation"]
        st.info(
            f"Selected narrative: {selected_narrative.get('narrative_title')} | "
            f"Recommended state: {selected_cls} | Next step: {selected_next_step}"
        )
        cv1, cv2, cv3, cv4 = st.columns(4)
        cv1.metric("Narrative", selected_narrative.get("id"))
        cv2.metric("Risk", selected_narrative.get("risk_level", "LOW"))
        cv3.metric(
            "NTI",
            f"{float(selected_narrative.get('nti_score') or 0):.1f}",
            delta=f"{float(selected_narrative.get('confidence') or 0):.0%} confidence",
            delta_color="off",
        )
        cv4.metric("Pending Assets", pending_by_narrative.get(selected_narrative.get("id"), 0))
        st.caption(f"Why this matters: {why_high_risk}")
        escalation_policy = priority_explanation.get("escalation_policy") or {}
        if escalation_policy:
            st.caption(
                "Escalation policy: "
                f"{escalation_policy.get('state')} | {escalation_policy.get('operator_action')}"
            )
        dashboard_common.render_data_status(
            freshness=dashboard_common.format_freshness(selected_narrative.get("created_at")),
            confidence=selected_narrative.get("confidence"),
            completeness=1.0 if selected_narrative.get("cluster_size") else 0.6,
            label="Selected narrative trust",
        )

    st.divider()

    st.subheader("Top Threats")
    if nti_all:
        nti_df = pd.DataFrame(nti_all)
        top5 = nti_df.sort_values("nti_score", ascending=False).head(5)
        for _, row in top5.iterrows():
            tier = row.get("tier", "LOW")
            color = dashboard_common.TIER_COLORS.get(tier, "#6b7280")
            narrative_id = row.get("narrative_id", "?")
            score = row.get("nti_score", 0)
            confidence = row.get("confidence", 0)
            ts = str(row.get("computed_at", ""))[:16]
            title = next(
                (
                    narrative.get("narrative_title")
                    for narrative in stored_narratives
                    if str(narrative.get("id")) == str(narrative_id)
                ),
                f"Narrative {narrative_id}",
            )
            narrative_row = narrative_lookup.get(str(narrative_id), {})
            classification, recommendation = dashboard_common.recommended_action_for_narrative(
                narrative_row or {"id": narrative_id, "risk_level": tier, "nti_score": score},
                pending_by_narrative,
                recent_deployments,
            )
            risk_reason = "NTI, spread, and actor signals require attention."
            if narrative_row:
                parsed_label = narrative_row.get("parsed_label") or {}
                risk_factors = parsed_label.get("risk_factors") or []
                if risk_factors:
                    risk_reason = "; ".join(risk_factors[:2])

            tc, sc, cc, dc, ac, fc = st.columns([4, 1, 1, 2, 2, 1])
            with tc:
                st.markdown(
                    f"<span style='color:{color};font-weight:700'>[{tier}]</span> {title}",
                    unsafe_allow_html=True,
                )
                st.caption(risk_reason)
            with sc:
                st.metric("NTI", f"{score:.1f}")
            with cc:
                st.metric("Conf", f"{confidence:.0%}")
            with dc:
                st.caption(ts)
            with ac:
                st.markdown(
                    f"<span style='color:{dashboard_common.classification_color(classification)};font-weight:700'>{classification}</span>",
                    unsafe_allow_html=True,
                )
                st.caption(recommendation)
            with fc:
                if st.button("Focus", key=f"focus_top_{narrative_id}"):
                    dashboard_common.focus_narrative(narrative_id, stage="Investigate")
    elif stored_narratives:
        stored_df = pd.DataFrame(stored_narratives)
        display_cols = [
            column
            for column in ["narrative_title", "risk_level", "cluster_size", "velocity", "created_at"]
            if column in stored_df.columns
        ]
        st.dataframe(stored_df[display_cols].head(5), use_container_width=True)
    else:
        st.info("No threat data yet - run the pipeline to generate NTI scores.")

    if operator_mode == "Executive":
        return

    st.divider()
    with st.expander("Additional Intelligence Context", expanded=False):
        st.subheader("Narrative Radar - Emerging Clusters")
        emerging = detect_emerging_narratives()
        if not emerging:
            st.success("No emerging narratives detected.")
        else:
            for index, posts in enumerate(emerging):
                with st.expander(f"Emerging Cluster {index + 1}  ({len(posts)} posts)", expanded=(index == 0)):
                    from app.intelligence.narrative_labeler import label_cluster

                    st.write(label_cluster(posts))

        st.divider()

        st.subheader("Active Narrative Clusters")
        st.caption("Produced by the pipeline run. Use these when you need broader cluster context.")
        if not stored_narratives:
            st.info("No clusters yet - run the pipeline.")
        else:
            for narrative_index, narrative in enumerate(stored_narratives[:10]):
                title = narrative.get("narrative_title") or f"Narrative {narrative.get('id')}"
                risk = narrative.get("risk_level", "LOW")
                nti_score = narrative.get("nti_score")
                size = narrative.get("cluster_size", "?")
                ts = str(narrative.get("created_at", ""))[:16]
                label_tag = dashboard_common.TIER_LABELS.get(risk, "[?]")
                label = f"{label_tag} {title} - {size} posts - {ts}"

                with st.expander(label, expanded=False):
                    ec1, ec2, ec3 = st.columns(3)
                    ec1.metric("Risk Level", risk)
                    ec2.metric("NTI Score", f"{nti_score:.1f}" if nti_score else "-")
                    ec3.metric("Posts", size)
                    ab1, ab2 = st.columns(2)
                    with ab1:
                        if st.button("Focus Narrative", key=f"focus_cluster_{narrative.get('id')}"):
                            dashboard_common.focus_narrative(narrative.get("id"), stage="Investigate")
                    with ab2:
                        if st.button("Generate Counter-Narrative", key=f"cn_{narrative_index}_{narrative.get('id')}"):
                            with st.spinner("Generating..."):
                                counter_narrative = generate_response(title, [])
                                st.success(counter_narrative)

        st.divider()

        st.subheader("Risk Heatmap")
        if stored_narratives:
            risk_data = [
                {
                    "narrative": (narrative.get("narrative_title") or f"Narrative {narrative.get('id')}")[:55],
                    "risk": narrative.get("risk_level", "LOW"),
                    "nti_score": narrative.get("nti_score") or 0.0,
                }
                for narrative in stored_narratives
            ]
            risk_df = pd.DataFrame(risk_data)
            risk_order = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
            risk_df["_ord"] = risk_df["risk"].map(risk_order).fillna(0)
            risk_df = risk_df.sort_values("_ord", ascending=False).drop(columns=["_ord"])
            if not risk_df.empty:
                fig_heat = px.bar(
                    risk_df,
                    x="nti_score",
                    y="narrative",
                    color="risk",
                    orientation="h",
                    title="Narrative Risk - NTI Score",
                    color_discrete_map=dashboard_common.TIER_COLORS,
                )
                fig_heat.update_layout(
                    yaxis={"categoryorder": "total ascending"},
                    height=max(300, len(risk_df) * 35),
                    margin=dict(l=10, r=10, t=40, b=10),
                )
                st.plotly_chart(fig_heat, use_container_width=True)
        else:
            st.info("No risk data yet.")


def render_top_threats(
    *,
    nti_all,
    stored_narratives,
    narrative_lookup,
    pending_by_narrative,
    recent_deployments,
):
    st.subheader("Top Threats")
    if nti_all:
        nti_df = pd.DataFrame(nti_all)
        top5 = nti_df.sort_values("nti_score", ascending=False).head(5)
        for _, row in top5.iterrows():
            tier = row.get("tier", "LOW")
            color = dashboard_common.TIER_COLORS.get(tier, "#6b7280")
            narrative_id = row.get("narrative_id", "?")
            score = row.get("nti_score", 0)
            confidence = row.get("confidence", 0)
            ts = str(row.get("computed_at", ""))[:16]
            title = next(
                (
                    narrative.get("narrative_title")
                    for narrative in stored_narratives
                    if str(narrative.get("id")) == str(narrative_id)
                ),
                f"Narrative {narrative_id}",
            )
            narrative_row = narrative_lookup.get(str(narrative_id), {})
            classification, recommendation = dashboard_common.recommended_action_for_narrative(
                narrative_row or {"id": narrative_id, "risk_level": tier, "nti_score": score},
                pending_by_narrative,
                recent_deployments,
            )
            risk_reason = "NTI, spread, and actor signals require attention."
            if narrative_row:
                parsed_label = narrative_row.get("parsed_label") or {}
                risk_factors = parsed_label.get("risk_factors") or []
                if risk_factors:
                    risk_reason = "; ".join(risk_factors[:2])
            tc, sc, cc, dc, ac, fc = st.columns([4, 1, 1, 2, 2, 1])
            with tc:
                st.markdown(
                    f"<span style='color:{color};font-weight:700'>[{tier}]</span> {title}",
                    unsafe_allow_html=True,
                )
                st.caption(risk_reason)
            with sc:
                st.metric("NTI", f"{score:.1f}")
            with cc:
                st.metric("Conf", f"{confidence:.0%}")
            with dc:
                st.caption(ts)
            with ac:
                st.markdown(
                    f"<span style='color:{dashboard_common.classification_color(classification)};font-weight:700'>{classification}</span>",
                    unsafe_allow_html=True,
                )
                st.caption(recommendation)
            with fc:
                if st.button("Focus", key=f"focus_top_{narrative_id}"):
                    dashboard_common.focus_narrative(narrative_id)
    elif stored_narratives:
        stored_df = pd.DataFrame(stored_narratives)
        display_cols = [
            column
            for column in ["narrative_title", "risk_level", "cluster_size", "velocity", "created_at"]
            if column in stored_df.columns
        ]
        st.dataframe(stored_df[display_cols].head(5), use_container_width=True)
    else:
        st.info("No threat data yet - run the pipeline to generate NTI scores.")


def render_alert_banners(*, alerts):
    critical_alerts = [a for a in alerts.get("alerts", []) if a.get("severity") == "critical"]
    warning_alerts = [a for a in alerts.get("alerts", []) if a.get("severity") == "warning"]
    last_run_status = dashboard_data.load_pipeline_last_run()
    last_run_age = (
        dashboard_common.age_minutes(last_run_status.get("started_at"))
        if last_run_status else None
    )

    for critical_alert in critical_alerts:
        st.error(f"CRITICAL - {critical_alert['message']}")
    for warning_alert in warning_alerts[:3]:
        st.warning(warning_alert["message"])
    if last_run_age is None:
        st.warning(
            "Pipeline freshness is unknown. No recent run metadata is available, "
            "so treat command decisions cautiously."
        )
    elif last_run_age > 60:
        st.warning(
            f"Pipeline data may be stale. Last observed run started {last_run_age} minutes ago."
        )
    elif last_run_age > 30:
        st.info(
            f"Pipeline is aging. Last observed run started {last_run_age} minutes ago."
        )
    if not dashboard_data.table_exists("collector_run_history"):
        st.info(
            "Some operational support data is incomplete in this environment. "
            "Collector history panels may show degraded or partial information."
        )


def render_additional_context(*, stored_narratives):
    with st.expander("Additional Intelligence Context", expanded=False):
        st.subheader("Narrative Radar - Emerging Clusters")
        emerging = detect_emerging_narratives()
        if not emerging:
            st.success("No emerging narratives detected.")
        else:
            for index, posts in enumerate(emerging):
                with st.expander(f"Emerging Cluster {index + 1}  ({len(posts)} posts)", expanded=(index == 0)):
                    from app.intelligence.narrative_labeler import label_cluster

                    st.write(label_cluster(posts))

        st.divider()

        st.subheader("Active Narrative Clusters")
        st.caption("Produced by the pipeline run. Use these when you need broader cluster context.")
        if not stored_narratives:
            st.info("No clusters yet - run the pipeline.")
        else:
            for narrative_index, narrative in enumerate(stored_narratives[:10]):
                title = narrative.get("narrative_title") or f"Narrative {narrative.get('id')}"
                risk = narrative.get("risk_level", "LOW")
                nti_score = narrative.get("nti_score")
                size = narrative.get("cluster_size", "?")
                ts = str(narrative.get("created_at", ""))[:16]
                label_tag = dashboard_common.TIER_LABELS.get(risk, "[?]")
                label = f"{label_tag} {title} - {size} posts - {ts}"

                with st.expander(label, expanded=False):
                    ec1, ec2, ec3 = st.columns(3)
                    ec1.metric("Risk Level", risk)
                    ec2.metric("NTI Score", f"{nti_score:.1f}" if nti_score else "-")
                    ec3.metric("Posts", size)
                    ab1, ab2 = st.columns(2)
                    with ab1:
                        if st.button("Focus Narrative", key=f"focus_cluster_{narrative.get('id')}"):
                            dashboard_common.focus_narrative(narrative.get("id"))
                    with ab2:
                        if st.button("Generate Counter-Narrative", key=f"cn_{narrative_index}_{narrative.get('id')}"):
                            with st.spinner("Generating..."):
                                counter_narrative = generate_response(title, [])
                                st.success(counter_narrative)

        st.divider()

        st.subheader("Risk Heatmap")
        if stored_narratives:
            risk_data = [
                {
                    "narrative": (narrative.get("narrative_title") or f"Narrative {narrative.get('id')}")[:55],
                    "risk": narrative.get("risk_level", "LOW"),
                    "nti_score": narrative.get("nti_score") or 0.0,
                }
                for narrative in stored_narratives
            ]
            risk_df = pd.DataFrame(risk_data)
            risk_order = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
            risk_df["_ord"] = risk_df["risk"].map(risk_order).fillna(0)
            risk_df = risk_df.sort_values("_ord", ascending=False).drop(columns=["_ord"])
            if not risk_df.empty:
                fig_heat = px.bar(
                    risk_df,
                    x="nti_score",
                    y="narrative",
                    color="risk",
                    orientation="h",
                    title="Narrative Risk - NTI Score",
                    color_discrete_map=dashboard_common.TIER_COLORS,
                )
                fig_heat.update_layout(
                    yaxis={"categoryorder": "total ascending"},
                    height=max(300, len(risk_df) * 35),
                    margin=dict(l=10, r=10, t=40, b=10),
                )
                st.plotly_chart(fig_heat, use_container_width=True)
        else:
            st.info("No risk data yet.")
