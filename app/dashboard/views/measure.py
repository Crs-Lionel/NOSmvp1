from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import streamlit as st

from app.dashboard import common as dashboard_common
from app.dashboard import data as dashboard_data


def _safe_metric_delta(value, *, signed=False, digits=1, suffix=""):
    if value is None:
        return "n/a"
    try:
        number = float(value)
        fmt = f"{{:{'+' if signed else ''}.{digits}f}}"
        return fmt.format(number) + suffix
    except Exception:
        return str(value)


def render_outcome_review(*, selected_narrative, recent_deployments):
    st.subheader("Outcome Review")
    selected_effectiveness = None
    if not selected_narrative:
        st.info("Select a narrative in the sidebar to review outcomes.")
        return selected_effectiveness

    selected_deployments = [
        row for row in recent_deployments
        if str(row.get("narrative_id")) == str(selected_narrative.get("id"))
    ]
    selected_total_reach = sum(int(row.get("reach_estimate") or 0) for row in selected_deployments)
    selected_total_engagements = 0
    selected_total_clicks = 0
    selected_total_shares = 0
    channel_breakdown = {}
    for row in selected_deployments:
        metrics = ((row.get("delivery_proof") or {}).get("normalized_metrics") or {})
        engagements = int(metrics.get("engagements") or 0)
        clicks = int(metrics.get("clicks") or 0)
        shares = int(metrics.get("shares") or 0)
        selected_total_engagements += engagements
        selected_total_clicks += clicks
        selected_total_shares += shares
        channel = str(row.get("channel") or "unknown")
        channel_breakdown.setdefault(
            channel,
            {"channel": channel, "deployments": 0, "reach": 0, "engagements": 0, "clicks": 0, "shares": 0},
        )
        channel_breakdown[channel]["deployments"] += 1
        channel_breakdown[channel]["reach"] += int(row.get("reach_estimate") or 0)
        channel_breakdown[channel]["engagements"] += engagements
        channel_breakdown[channel]["clicks"] += clicks
        channel_breakdown[channel]["shares"] += shares
    all_trajectories = dashboard_data.load_narrative_trajectories()
    selected_trajectories = [
        row for row in all_trajectories
        if str(row.get("narrative_id")) == str(selected_narrative.get("id"))
    ]
    try:
        from app.services.trajectory_tracker import compute_effectiveness

        selected_effectiveness = compute_effectiveness(str(selected_narrative.get("id")))
    except Exception:
        selected_effectiveness = None

    ox1, ox2, ox3 = st.columns(3)
    ox1.metric("Narrative", selected_narrative.get("id"))
    ox2.metric("Deployments", len(selected_deployments))
    ox3.metric("Trajectory Points", len(selected_trajectories))
    dashboard_common.render_data_status(
        freshness=dashboard_common.format_freshness(selected_narrative.get("created_at")),
        confidence=selected_narrative.get("confidence"),
        completeness=min(1.0, len(selected_trajectories) / 3 if selected_trajectories else 0.0),
        label="Outcome trust",
    )

    if selected_effectiveness and selected_effectiveness.get("attribution") != "INSUFFICIENT_DATA":
        attribution = selected_effectiveness.get("attribution", "UNKNOWN")
        label = {
            "CAUSAL": "Causal",
            "CONTRIBUTING": "Contributing",
            "ORGANIC_DECAY": "Organic Decay",
            "NEUTRAL_OR_WORSE": "Neutral or Worse",
        }.get(attribution, attribution)
        oy1, oy2, oy3 = st.columns(3)
        oy1.metric("Effectiveness", label)
        oy2.metric("NTI Delta", f"{selected_effectiveness.get('nti_delta', 0):+.1f}")
        oy3.metric("Intervention Effect", f"{selected_effectiveness.get('intervention_effect', 0):+.1f}")

    if selected_deployments:
        dep_status_counts = {}
        for dep in selected_deployments:
            status = str(dep.get("deployment_status", "unknown"))
            dep_status_counts[status] = dep_status_counts.get(status, 0) + 1
        dz1, dz2, dz3, dz4 = st.columns(4)
        dz1.metric("Successful Deployments", dep_status_counts.get("sent", 0) + dep_status_counts.get("logged", 0))
        dz2.metric("Failed/Blocked", dep_status_counts.get("failed", 0) + dep_status_counts.get("dead_letter", 0))
        dz3.metric("Reach", f"{selected_total_reach:,}")
        dz4.metric("Engagements", f"{selected_total_engagements:,}")
        st.caption(
            "Use this view to determine whether approved action changed NTI, reach, "
            "or downstream effectiveness for the selected narrative."
        )
        st.dataframe(pd.DataFrame(selected_deployments), use_container_width=True)
        telemetry_cols = st.columns(3)
        telemetry_cols[0].metric("Clicks", f"{selected_total_clicks:,}")
        telemetry_cols[1].metric("Shares", f"{selected_total_shares:,}")
        telemetry_cols[2].metric("Channels Active", len(channel_breakdown))
        if channel_breakdown:
            with st.expander("Channel Outcome Summary", expanded=False):
                st.dataframe(
                    pd.DataFrame(channel_breakdown.values()).sort_values(
                        ["engagements", "reach"], ascending=False
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
                st.caption(
                    "This summary acts as the operator-facing variant/channel outcome view when A/B telemetry is present."
                )

    if selected_trajectories:
        traj_df = pd.DataFrame(selected_trajectories)
        if "recorded_at" in traj_df.columns:
            traj_df["recorded_at"] = pd.to_datetime(traj_df["recorded_at"], errors="coerce", utc=True)
        if "snapshot_type" in traj_df.columns and "nti_score" in traj_df.columns:
            st.plotly_chart(
                px.line(
                    traj_df,
                    x="recorded_at",
                    y="nti_score",
                    color="snapshot_type",
                    markers=True,
                    title="Selected Narrative NTI Trajectory",
                ),
                use_container_width=True,
            )
    elif selected_deployments:
        dashboard_common.render_empty_state(
            "Deployments exist, but trajectory data has not matured yet.",
            last_update=selected_narrative.get("created_at"),
            next_action="Return after the post-action measurement window has elapsed.",
        )
    else:
        dashboard_common.render_empty_state(
            "No deployments recorded yet for the selected narrative.",
            last_update=selected_narrative.get("created_at"),
            next_action="Approve and deploy assets in the Respond view before measuring outcomes.",
        )

    if selected_effectiveness and selected_effectiveness.get("attribution") != "INSUFFICIENT_DATA":
        st.markdown("**Outcome explanation**")
        st.write(
            "The selected narrative currently evaluates as "
            f"`{selected_effectiveness.get('attribution', 'UNKNOWN')}` with NTI change "
            f"{selected_effectiveness.get('nti_delta', 0):+.1f}. "
            f"Estimated intervention effect is {selected_effectiveness.get('intervention_effect', 0):+.1f} points "
            f"against expected organic decay of {selected_effectiveness.get('organic_decay_expected', 0):.1f} points."
        )
        st.markdown("**Recommended next adjustment**")
        attr = selected_effectiveness.get("attribution")
        if attr == "CAUSAL":
            st.write("Maintain the current framing and monitor for reactivation or mutation.")
        elif attr == "CONTRIBUTING":
            st.write("Keep the current response live, but test stronger framing or additional channels.")
        elif attr == "ORGANIC_DECAY":
            st.write("Avoid over-investing. Continue monitoring and preserve resources for stronger threats.")
        else:
            st.write("Revise the asset package, reassess channel fit, and consider a new response strategy.")
        st.caption(
            "Feedback path: use this outcome to decide whether the next response should reinforce, revise, or retire the current narrative strategy."
        )

    return selected_effectiveness


def render_response_effectiveness(*, selected_effectiveness):
    st.subheader("Response Effectiveness")
    try:
        from app.services.response_effectiveness import (
            get_effectiveness_methodology,
            get_effectiveness_summary,
            get_outcome_next_steps,
        )
        from app.services.trajectory_tracker import get_trajectory_methodology

        effectiveness = get_effectiveness_summary()
        methodology = get_effectiveness_methodology()
        trajectory_methodology = get_trajectory_methodology()
        if selected_effectiveness and selected_effectiveness.get("attribution") != "INSUFFICIENT_DATA":
            selected_attr = selected_effectiveness.get("attribution", "UNKNOWN")
            {
                "CAUSAL": st.success,
                "CONTRIBUTING": st.info,
                "ORGANIC_DECAY": st.warning,
                "NEUTRAL_OR_WORSE": st.error,
            }.get(selected_attr, st.info)(
                f"Selected narrative outcome: {selected_attr} | "
                f"NTI delta {selected_effectiveness.get('nti_delta', 0):+.1f} | "
                f"Intervention effect {selected_effectiveness.get('intervention_effect', 0):+.1f}"
            )
        ef1, ef2, ef3, ef4 = st.columns(4)
        ef1.metric("Total Evaluated", effectiveness.get("total_evaluated", 0))
        ef2.metric("Effective", effectiveness.get("effective", 0), delta=f"{effectiveness.get('effectiveness_rate', 0)*100:.0f}% rate")
        ef3.metric("Neutral", effectiveness.get("neutral", 0))
        ef4.metric("Ineffective", effectiveness.get("ineffective", 0))
        dashboard_common.render_data_status(
            confidence=(
                {"HIGH": 0.9, "MEDIUM": 0.6, "LOW": 0.3}.get(
                    effectiveness.get("confidence_label"), 0.0
                )
            ),
            completeness=1.0 if effectiveness.get("total_evaluated", 0) >= 10 else 0.4,
            label=(
                f"Measurement maturity: {effectiveness.get('maturity', 'unknown')} | "
                f"Confidence: {effectiveness.get('confidence_label', 'INSUFFICIENT')}"
            ),
        )

        avg_delta = effectiveness.get("avg_velocity_delta", 0.0)
        if effectiveness.get("total_evaluated", 0) > 0:
            if avg_delta < -0.1:
                st.success(f"Responses are reducing narrative velocity on average ({avg_delta:+.3f}x)")
            elif avg_delta > 0.1:
                st.warning(f"Responses may be amplifying narratives on average ({avg_delta:+.3f}x)")
            else:
                st.info(f"Responses have neutral effect on velocity ({avg_delta:+.3f}x)")
        else:
            st.info("No evaluated deployments yet - effectiveness is measured 2h after deployment.")

        st.caption(effectiveness.get("inference_guidance", ""))
        baseline_comparison = effectiveness.get("baseline_comparison") or {}
        if baseline_comparison:
            st.caption(
                "Baseline comparison: "
                + str(baseline_comparison.get("summary", "No baseline comparison available."))
            )
        inferred = effectiveness.get("inferred_contribution")
        if inferred:
            st.caption(f"Inferred contribution label: {inferred}")
        st.markdown("**Recommended next steps**")
        for step in get_outcome_next_steps(selected_effectiveness):
            st.write(f"- {step}")

        by_channel = effectiveness.get("by_channel") or []
        if by_channel:
            st.markdown("**Per-channel effectiveness**")
            st.dataframe(pd.DataFrame(by_channel), use_container_width=True, hide_index=True)

        by_format = effectiveness.get("by_format") or []
        if by_format:
            st.markdown("**Per-format effectiveness**")
            st.dataframe(pd.DataFrame(by_format), use_container_width=True, hide_index=True)

        by_strategy = effectiveness.get("by_strategy") or []
        if by_strategy:
            st.markdown("**Per-strategy effectiveness**")
            st.dataframe(pd.DataFrame(by_strategy), use_container_width=True, hide_index=True)

        with st.expander("Effectiveness Methodology", expanded=False):
            st.write(f"Evaluation window: {methodology.get('evaluation_window_hours')} hours")
            st.write(f"Effective threshold: {methodology.get('effective_threshold')}")
            st.write(f"Ineffective threshold: {methodology.get('ineffective_threshold')}")
            st.write(f"Observed change: {methodology.get('observed_change')}")
            st.write(f"Inferred contribution: {methodology.get('inferred_contribution')}")
            st.write(f"Insufficient data rule: {methodology.get('insufficient_data_rule')}")

        with st.expander("Trajectory Methodology", expanded=False):
            st.write(f"Tracked windows: {', '.join(trajectory_methodology.get('tracked_windows', []))}")
            st.write(f"Causal threshold: {trajectory_methodology.get('causal_threshold')}")
            st.write(f"Contributing threshold: {trajectory_methodology.get('contributing_threshold')}")
            st.write(f"Organic decay model: {trajectory_methodology.get('organic_decay_model')}")
            st.write(f"Attribution caution: {trajectory_methodology.get('attribution_caution')}")
    except Exception as effectiveness_exc:
        st.info(f"Effectiveness data unavailable: {effectiveness_exc}")


def render_nti_and_trajectory(*, stored_narratives, selected_narrative):
    st.subheader("Narrative Threat Index (NTI)")
    st.caption("Behavioral, bias-free composite scoring - no external ratings")
    try:
        nti_scores = dashboard_data.load_nti_scores(limit=100)
        if nti_scores:
            nti_df = pd.DataFrame(nti_scores)
            nt1, nt2 = st.columns([1, 2])
            with nt1:
                tier_counts = nti_df["tier"].value_counts().reset_index()
                tier_counts.columns = ["tier", "count"]
                st.plotly_chart(
                    px.pie(tier_counts, names="tier", values="count", title="NTI Tier Distribution", color="tier", color_discrete_map=dashboard_common.TIER_COLORS),
                    use_container_width=True,
                )
            with nt2:
                st.caption("Top Threats by NTI Score")
                top10 = nti_df.sort_values("nti_score", ascending=False).head(10)
                display_cols = [c for c in ["narrative_id", "nti_score", "tier", "confidence", "weight_set_name", "computed_at"] if c in top10.columns]
                st.dataframe(top10[display_cols], use_container_width=True)

            if "nti_score" in nti_df.columns:
                fig_hist = px.histogram(nti_df, x="nti_score", nbins=20, title="NTI Score Distribution", color_discrete_sequence=["#6366f1"])
                for value, color, label in [(30, "yellow", "MEDIUM"), (55, "orange", "HIGH"), (75, "red", "CRITICAL")]:
                    fig_hist.add_vline(x=value, line_dash="dash", line_color=color, annotation_text=label)
                st.plotly_chart(fig_hist, use_container_width=True)

            top_row = nti_df.sort_values("nti_score", ascending=False).iloc[0]
            drivers = top_row.get("drivers", [])
            if drivers and isinstance(drivers, list):
                drivers_df = pd.DataFrame(drivers)
                if "signal" in drivers_df.columns and "contribution" in drivers_df.columns:
                    st.plotly_chart(
                        px.bar(
                            drivers_df.sort_values("contribution", ascending=True),
                            x="contribution",
                            y="signal",
                            orientation="h",
                            title=f"Signal Contributions - Top Threat (Narrative {top_row.get('narrative_id')})",
                            color="contribution",
                            color_continuous_scale="Reds",
                        ),
                        use_container_width=True,
                    )
        else:
            st.info("No NTI scores yet - computed during pipeline runs.")
    except Exception as nti_exc:
        st.info(f"NTI data unavailable: {nti_exc}")

    st.divider()

    st.subheader("NTI Trajectory")
    st.caption("Narrative threat index before, during, and after counter-narrative deployment.")
    try:
        traj_data = dashboard_data.load_narrative_trajectories()
        if traj_data and stored_narratives:
            traj_by_nid: dict = {}
            for trajectory in traj_data:
                traj_by_nid.setdefault(str(trajectory.get("narrative_id")), []).append(trajectory)
            traj_opts = {
                f"{dashboard_common.resolve_narrative_title(narrative, fallback='Narrative ' + str(narrative.get('id')))} [{narrative.get('risk_level', 'LOW')}]": str(narrative.get('id'))
                for narrative in stored_narratives
                if str(narrative.get("id")) in traj_by_nid
            }
            if traj_opts:
                traj_default_idx = 0
                if selected_narrative:
                    traj_values = list(traj_opts.values())
                    try:
                        traj_default_idx = next(i for i, val in enumerate(traj_values) if str(val) == str(selected_narrative.get("id")))
                    except StopIteration:
                        traj_default_idx = 0
                traj_sel = st.selectbox("Select narrative:", list(traj_opts.keys()), index=traj_default_idx, key="traj_select")
                traj_nid = traj_opts[traj_sel]
                snaps = traj_by_nid.get(traj_nid, [])
                if snaps:
                    snap_order = {"pre_deploy": 0, "t24h": 1, "t72h": 2, "current": 3}
                    snap_df = pd.DataFrame(snaps)
                    snap_df["_ord"] = snap_df["snapshot_type"].map(snap_order).fillna(99)
                    snap_df = snap_df.sort_values("_ord").drop(columns=["_ord"])

                    pre = next((snap for snap in snaps if snap.get("snapshot_type") == "pre_deploy"), None)
                    t24 = next((snap for snap in snaps if snap.get("snapshot_type") == "t24h"), None)
                    t72 = next((snap for snap in snaps if snap.get("snapshot_type") == "t72h"), None)

                    tr1, tr2, tr3 = st.columns(3)
                    if pre and pre.get("nti_score") is not None:
                        tr1.metric("Pre-Deploy NTI", f"{pre['nti_score']:.1f}", delta=pre.get("nti_tier"))
                    if t24 and t24.get("nti_score") is not None:
                        d24 = f"{t24['nti_score'] - pre['nti_score']:+.1f}" if pre and pre.get("nti_score") is not None else None
                        tr2.metric("T+24h NTI", f"{t24['nti_score']:.1f}", delta=d24, delta_color="inverse")
                    if t72 and t72.get("nti_score") is not None:
                        d72 = f"{t72['nti_score'] - pre['nti_score']:+.1f}" if pre and pre.get("nti_score") is not None else None
                        tr3.metric("T+72h NTI", f"{t72['nti_score']:.1f}", delta=d72, delta_color="inverse")

                    if "nti_score" in snap_df.columns and snap_df["nti_score"].notna().any():
                        fig_traj = px.line(
                            snap_df.dropna(subset=["nti_score"]),
                            x="snapshot_type",
                            y="nti_score",
                            markers=True,
                            title=f"NTI Trajectory - {traj_sel[:60]}",
                            labels={"snapshot_type": "Checkpoint", "nti_score": "NTI Score"},
                            color_discrete_sequence=["#6366f1"],
                        )
                        for value, color, label in [(75, "red", "CRITICAL"), (55, "orange", "HIGH")]:
                            fig_traj.add_hline(y=value, line_dash="dash", line_color=color, annotation_text=label)
                        fig_traj.update_layout(
                            xaxis_categoryorder="array",
                            xaxis_categoryarray=["pre_deploy", "t24h", "t72h", "current"],
                        )
                        st.plotly_chart(fig_traj, use_container_width=True)

                    st.dataframe(snap_df, use_container_width=True)
                    try:
                        from app.services.trajectory_tracker import compute_effectiveness

                        eff2 = compute_effectiveness(traj_nid)
                        if eff2 and eff2.get("attribution") != "INSUFFICIENT_DATA":
                            attr = eff2.get("attribution", "UNKNOWN")
                            {
                                "CAUSAL": st.success,
                                "CONTRIBUTING": st.info,
                                "ORGANIC_DECAY": st.warning,
                                "NEUTRAL_OR_WORSE": st.error,
                            }.get(attr, st.info)(
                                f"Attribution: {attr} - "
                                f"NTI delta: {eff2.get('nti_delta', 0):+.1f} | "
                                f"Intervention effect: {eff2.get('intervention_effect', 0):+.1f} pts "
                                f"(organic decay expected: {eff2.get('organic_decay_expected', 0):.1f} pts)"
                            )
                    except Exception:
                        pass
            else:
                st.info("No trajectory data for any narrative - collected at 24h and 72h after deployment.")
        elif traj_data:
            st.info("Trajectory data found but no matching stored narratives.")
        else:
            st.info("No trajectory data yet - collected at 24h and 72h after deployment.")
    except Exception as traj_exc:
        st.info(f"Trajectory data unavailable: {traj_exc}")


def render_roi_metrics():
    st.subheader("ROI Metrics")
    st.caption("Mean time to detection, response effectiveness, and intervention ROI")
    try:
        roi, roi_trend = dashboard_data.load_roi_metrics()
        if roi and "error" not in roi:
            r1, r2, r3, r4, r5, r6 = st.columns(6)
            r1.metric("Detected", roi.get("narratives_detected", 0))
            r2.metric("Deployed", roi.get("narratives_deployed", 0))
            r3.metric("MTTD", roi.get("mttd_label", "N/A"))
            r4.metric("MTTR", roi.get("mttr_label", "N/A"))
            r5.metric("Effectiveness", f"{roi.get('effectiveness_rate', 0) * 100:.0f}%")
            r6.metric("Total Reach", f"{roi.get('total_reach', 0):,}")

            roi1, roi2 = st.columns(2)
            with roi1:
                risk_distribution = roi.get("risk_distribution", {})
                if risk_distribution:
                    rd_df = pd.DataFrame(
                        [{"risk": key, "count": value} for key, value in risk_distribution.items()]
                    )
                    st.plotly_chart(
                        px.pie(
                            rd_df,
                            names="risk",
                            values="count",
                            title="Risk Distribution (detection window)",
                            color="risk",
                            color_discrete_map=dashboard_common.TIER_COLORS,
                        ),
                        use_container_width=True,
                    )
            with roi2:
                approval_health = {
                    "Pending": roi.get("pending_approvals", 0),
                    "Approved": roi.get("approved_total", 0),
                    "Rejected": roi.get("rejected_total", 0),
                }
                aq_df = pd.DataFrame(
                    [{"status": key, "count": value} for key, value in approval_health.items()]
                )
                st.plotly_chart(
                    px.bar(
                        aq_df,
                        x="status",
                        y="count",
                        title="Approval Queue Health",
                        color="status",
                        color_discrete_map={
                            "Pending": "#eab308",
                            "Approved": "#22c55e",
                            "Rejected": "#dc2626",
                        },
                    ),
                    use_container_width=True,
                )

            nti_feedback_count = roi.get("nti_feedback_count", 0)
            if nti_feedback_count > 0:
                st.subheader("NTI Calibration Health")
                nc1, nc2, nc3 = st.columns(3)
                nc1.metric("Feedback Items", nti_feedback_count)
                nc2.metric("Upgrade Rate", f"{roi.get('nti_upgrade_rate', 0) * 100:.0f}%")
                nc3.metric("Downgrade Rate", f"{roi.get('nti_downgrade_rate', 0) * 100:.0f}%")

            if roi_trend:
                trend_df = pd.DataFrame(roi_trend)
                if "computed_at" in trend_df.columns:
                    trend_df["computed_at"] = pd.to_datetime(
                        trend_df["computed_at"], errors="coerce", utc=True
                    )
                    if "narratives_detected" in trend_df.columns:
                        st.plotly_chart(
                            px.line(
                                trend_df,
                                x="computed_at",
                                y=["narratives_detected", "narratives_deployed"],
                                title="Narratives Detected vs Deployed Over Time",
                                labels={"value": "Count", "variable": "Metric"},
                            ),
                            use_container_width=True,
                        )
                    if "mttd_minutes" in trend_df.columns and "mttr_minutes" in trend_df.columns:
                        st.plotly_chart(
                            px.line(
                                trend_df,
                                x="computed_at",
                                y=["mttd_minutes", "mttr_minutes"],
                                title="MTTD & MTTR Trend (minutes)",
                                labels={"value": "Minutes", "variable": "Metric"},
                            ),
                            use_container_width=True,
                        )
            st.caption(
                f"Last computed: {str(roi.get('computed_at', 'N/A'))[:19]} UTC | "
                f"Window: {roi.get('window_hours', 168)}h"
            )
        else:
            st.info("No ROI data yet - computed at the end of each pipeline run.")
    except Exception as roi_exc:
        st.info(f"ROI metrics unavailable: {roi_exc}")


def render_action_history(*, selected_narrative, stored_narratives):
    st.subheader("Action History")
    st.caption("Deployed counter-narrative actions and their measured outcomes from the ontology graph.")
    try:
        action_summary = dashboard_data.load_action_effectiveness_summary()
        ah1, ah2, ah3, ah4 = st.columns(4)
        ah1.metric("Total Actions (30d)", action_summary.get("total_actions", 0))
        ah2.metric(
            "Effective",
            action_summary.get("effective", 0),
            delta=f"{action_summary.get('effectiveness_rate', 0) * 100:.0f}% rate",
        )
        ah3.metric("Ineffective", action_summary.get("ineffective", 0))
        ah4.metric("Avg NTI Delta", _safe_metric_delta(action_summary.get("avg_nti_delta"), signed=True))

        by_channel = action_summary.get("by_channel", {})
        if by_channel:
            channel_df = pd.DataFrame(
                [
                    {
                        "channel": channel,
                        "actions": values.get("actions", 0),
                        "effective": values.get("effective", 0),
                        "rate": round(values.get("effectiveness_rate", 0) * 100, 1),
                    }
                    for channel, values in by_channel.items()
                ]
            )
            ahc1, ahc2 = st.columns(2)
            with ahc1:
                st.plotly_chart(
                    px.bar(
                        channel_df,
                        x="channel",
                        y="actions",
                        color="rate",
                        color_continuous_scale="RdYlGn",
                        title="Actions by Channel (color = effectiveness %)",
                        labels={"actions": "# Actions", "rate": "Effective %"},
                    ),
                    use_container_width=True,
                )
            with ahc2:
                st.dataframe(channel_df, use_container_width=True)

        if stored_narratives:
            narrative_pool = stored_narratives[:30]
            narrative_labels = [
                dashboard_common.narrative_option_label(item, max_len=60)
                for item in narrative_pool
            ]
            default_index = 0
            if selected_narrative:
                try:
                    default_index = next(
                        index
                        for index, item in enumerate(narrative_pool)
                        if str(item.get("id")) == str(selected_narrative.get("id"))
                    )
                except StopIteration:
                    default_index = 0
            selected_label = st.selectbox(
                "Narrative action detail:",
                options=narrative_labels,
                index=default_index,
                key="action_history_sel",
            )
            selected_id = narrative_pool[narrative_labels.index(selected_label)].get("id")
            try:
                from app.ontology.action_writer import get_actions_for_narrative
                from app.storage.database import get_cursor as _gc

                with _gc() as action_cursor:
                    actions = get_actions_for_narrative(action_cursor, selected_id, limit=20)
                if actions:
                    st.dataframe(pd.DataFrame(actions), use_container_width=True)
                else:
                    dashboard_common.render_empty_state(
                        "No actions recorded for this narrative yet.",
                        last_update=selected_narrative.get("created_at") if selected_narrative else None,
                        next_action="Deploy a response for this narrative to populate measured action history.",
                    )
            except Exception as action_detail_exc:
                st.info(f"Action detail unavailable: {action_detail_exc}")
        else:
            st.info("No actions yet - recorded automatically after each counter-narrative deployment.")
    except Exception as action_exc:
        st.info(f"Action history unavailable: {action_exc}")


def render_brief_export(*, selected_narrative, stored_narratives):
    st.subheader("Analyst Brief Export")
    st.caption(
        "Generate a formatted intelligence brief - suitable for executive reporting, "
        "client deliverables, and legal evidence packages."
    )

    if "brief_html" not in st.session_state:
        st.session_state.brief_html = {}
    if "brief_pdf_bytes" not in st.session_state:
        st.session_state.brief_pdf_bytes = {}
    if "brief_json_str" not in st.session_state:
        st.session_state.brief_json_str = {}

    try:
        if stored_narratives:
            brief_options = {
                dashboard_common.narrative_option_label(row, max_len=70): row.get("id")
                for row in stored_narratives[:50]
            }
            default_index = 0
            if selected_narrative:
                brief_values = list(brief_options.values())
                try:
                    default_index = next(
                        index
                        for index, value in enumerate(brief_values)
                        if str(value) == str(selected_narrative.get("id"))
                    )
                except StopIteration:
                    default_index = 0
            selected_label = st.selectbox(
                "Select narrative for brief",
                list(brief_options.keys()),
                index=default_index,
                key="brief_narrative_sel",
            )
            selected_id = brief_options[selected_label]

            bf1, bf2, bf3 = st.columns(3)
            with bf1:
                if st.button("Preview HTML Brief", key="brief_html_btn"):
                    with st.spinner("Generating brief..."):
                        try:
                            from app.intelligence.brief_exporter import export_brief_html

                            st.session_state.brief_html[selected_id] = export_brief_html(selected_id)
                        except Exception as brief_html_exc:
                            st.error(f"Brief generation failed: {brief_html_exc}")
            with bf2:
                if st.button("Generate PDF", key="brief_pdf_btn"):
                    with st.spinner("Rendering PDF (requires WeasyPrint)..."):
                        try:
                            from app.intelligence.brief_exporter import export_brief_pdf
                            from app.intelligence.brief_exporter import export_brief_html

                            pdf_bytes = export_brief_pdf(selected_id)
                            if pdf_bytes:
                                st.session_state.brief_pdf_bytes[selected_id] = pdf_bytes
                            else:
                                st.error("PDF export returned empty bytes.")
                        except RuntimeError as runtime_exc:
                            st.warning(str(runtime_exc))
                            try:
                                st.session_state.brief_html[selected_id] = export_brief_html(selected_id)
                                st.info("HTML brief fallback generated. Use browser preview or print-to-PDF.")
                            except Exception as fallback_exc:
                                st.error(f"HTML fallback failed: {fallback_exc}")
                        except Exception as pdf_exc:
                            st.warning(f"PDF export failed: {pdf_exc}")
                            try:
                                st.session_state.brief_html[selected_id] = export_brief_html(selected_id)
                                st.info("HTML brief fallback generated. Use browser preview or print-to-PDF.")
                            except Exception as fallback_exc:
                                st.error(f"HTML fallback failed: {fallback_exc}")
            with bf3:
                if st.button("Generate JSON", key="brief_json_btn"):
                    with st.spinner("Building brief data..."):
                        try:
                            from app.intelligence.analyst_brief import generate_brief

                            brief_data = generate_brief(selected_id)
                            st.session_state.brief_json_str[selected_id] = json.dumps(
                                brief_data, indent=2, default=str
                            )
                        except Exception as brief_json_exc:
                            st.error(f"JSON brief failed: {brief_json_exc}")

            if selected_id in st.session_state.brief_html:
                st.components.v1.html(
                    st.session_state.brief_html[selected_id], height=600, scrolling=True
                )

                st.download_button(
                    label="Download HTML Brief",
                    data=st.session_state.brief_html[selected_id],
                    file_name=f"narrative_{selected_id}_brief.html",
                    mime="text/html",
                    key=f"dl_html_{selected_id}",
                )

            if selected_id in st.session_state.brief_pdf_bytes:
                st.download_button(
                    label="Download PDF Brief",
                    data=st.session_state.brief_pdf_bytes[selected_id],
                    file_name=f"narrative_{selected_id}_brief.pdf",
                    mime="application/pdf",
                    key=f"dl_pdf_{selected_id}",
                )
            if selected_id in st.session_state.brief_json_str:
                st.download_button(
                    label="Download JSON Brief",
                    data=st.session_state.brief_json_str[selected_id],
                    file_name=f"narrative_{selected_id}_brief.json",
                    mime="application/json",
                    key=f"dl_json_{selected_id}",
                )
        else:
            st.info("No narratives in database - run the pipeline first.")
    except Exception as brief_exc:
        st.info(f"Brief export unavailable: {brief_exc}")


def render_ontology_intelligence():
    st.subheader("Psychological Vectors")
    st.caption("Emotional dimensions exploited by active narratives - from EVOKES edges in the ontology graph.")
    try:
        from app.storage.database import get_cursor as _gc
        from app.storage.sql_backend import execute as _sqlex

        with _gc() as pv_cursor:
            pv_rows = _sqlex(
                pv_cursor.connection if hasattr(pv_cursor, "connection") else pv_cursor,
                """
                SELECT pv.vector_type, COUNT(e.source_id) AS narrative_count,
                       AVG(n.nti_score) AS avg_nti
                FROM ont_psych_vectors pv
                LEFT JOIN ont_edges e ON e.target_id = pv.id AND e.rel_type = 'EVOKES'
                LEFT JOIN ont_narratives n ON n.id = e.source_id
                GROUP BY pv.vector_type
                ORDER BY narrative_count DESC
                """,
                (),
            ).fetchall() or []

        if pv_rows:
            pv_df = pd.DataFrame([dict(row) for row in pv_rows])
            emotion_colors = {
                "FEAR": "#dc2626",
                "ANGER": "#f97316",
                "DISGUST": "#84cc16",
                "PRIDE": "#3b82f6",
                "HOPE": "#22c55e",
                "OUTRAGE": "#a855f7",
                "ANXIETY": "#f59e0b",
                "GRIEF": "#64748b",
            }
            pv1, pv2 = st.columns(2)
            with pv1:
                st.plotly_chart(
                    px.bar(
                        pv_df,
                        x="vector_type",
                        y="narrative_count",
                        color="vector_type",
                        color_discrete_map=emotion_colors,
                        title="Narratives by Psychological Vector",
                        labels={"vector_type": "Emotion", "narrative_count": "Narratives"},
                    ),
                    use_container_width=True,
                )
            with pv2:
                pv_nti = pv_df.dropna(subset=["avg_nti"])
                if not pv_nti.empty:
                    st.plotly_chart(
                        px.bar(
                            pv_nti.sort_values("avg_nti", ascending=False),
                            x="vector_type",
                            y="avg_nti",
                            color="vector_type",
                            color_discrete_map=emotion_colors,
                            title="Average NTI by Emotional Vector",
                            labels={"vector_type": "Emotion", "avg_nti": "Avg NTI"},
                        ),
                        use_container_width=True,
                    )
                else:
                    st.info("NTI data for vectors pending first pipeline run.")
        else:
            st.info("No psychological vector data yet - populated during pipeline runs when LLM identifies exploited emotions.")
    except Exception as pv_exc:
        st.info(f"Psychological vectors unavailable: {pv_exc}")

    st.divider()
    st.subheader("Location Intelligence")
    st.caption("Geographic distribution of narrative activity - derived from OBSERVED_IN edges.")
    try:
        from app.storage.database import get_cursor as _gc
        from app.storage.sql_backend import execute as _sqlex

        with _gc() as loc_cursor:
            loc_rows = _sqlex(
                loc_cursor.connection if hasattr(loc_cursor, "connection") else loc_cursor,
                """
                SELECT l.name, l.country_code,
                       COUNT(e.source_id) AS narrative_count,
                       AVG(n.nti_score) AS avg_nti,
                       MAX(n.nti_score) AS max_nti
                FROM ont_locations l
                LEFT JOIN ont_edges e ON e.target_id = l.id AND e.rel_type = 'OBSERVED_IN'
                LEFT JOIN ont_narratives n ON n.id = e.source_id
                GROUP BY l.name, l.country_code
                ORDER BY narrative_count DESC
                LIMIT 30
                """,
                (),
            ).fetchall() or []

        if loc_rows:
            loc_df = pd.DataFrame([dict(row) for row in loc_rows])
            lo1, lo2 = st.columns(2)
            with lo1:
                st.plotly_chart(
                    px.bar(
                        loc_df.head(15),
                        x="narrative_count",
                        y="name",
                        orientation="h",
                        color="avg_nti",
                        color_continuous_scale="Reds",
                        title="Top 15 Locations by Narrative Activity",
                        labels={"name": "Location", "narrative_count": "Narratives", "avg_nti": "Avg NTI"},
                    ),
                    use_container_width=True,
                )
            with lo2:
                loc_nti = loc_df.dropna(subset=["avg_nti"])
                if not loc_nti.empty:
                    st.plotly_chart(
                        px.scatter(
                            loc_nti,
                            x="narrative_count",
                            y="avg_nti",
                            text="name",
                            size="max_nti",
                            color="avg_nti",
                            color_continuous_scale="YlOrRd",
                            title="Activity Volume vs. Avg NTI by Location",
                            labels={
                                "narrative_count": "# Narratives",
                                "avg_nti": "Avg NTI",
                                "max_nti": "Peak NTI",
                            },
                        ),
                        use_container_width=True,
                    )
                else:
                    st.info("NTI data for locations pending first pipeline run.")
            st.dataframe(loc_df, use_container_width=True)
        else:
            st.info("No location data yet - populated during pipeline runs from OBSERVED_IN edges.")
    except Exception as loc_exc:
        st.info(f"Location intelligence unavailable: {loc_exc}")

    st.divider()
    st.subheader("Ontology Search")
    st.caption("Semantic search across all narratives in the knowledge graph.")
    try:
        search_query = st.text_input(
            "Search narratives:",
            placeholder="e.g. election fraud disinformation, vaccine hesitancy, economic instability",
            key="ont_search_query",
        )
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            search_platform = st.selectbox(
                "Platform filter",
                ["(all)", "twitter", "reddit", "news"],
                key="ont_srch_platform",
            )
        with sc2:
            search_risk = st.selectbox(
                "Min risk",
                ["(any)", "LOW", "MEDIUM", "HIGH", "CRITICAL"],
                key="ont_srch_risk",
            )
        with sc3:
            search_emotion = st.selectbox(
                "Emotion filter",
                ["(any)", "FEAR", "ANGER", "PRIDE", "DISGUST", "HOPE", "OUTRAGE", "ANXIETY", "GRIEF"],
                key="ont_srch_emotion",
            )

        if search_query and st.button("Search", key="ont_search_btn"):
            try:
                from app.ontology.semantic_query import hybrid_search
                from app.storage.database import get_cursor as _gc

                filters = {}
                if search_platform != "(all)":
                    filters["platform"] = search_platform
                if search_risk != "(any)":
                    filters["risk_level"] = search_risk
                if search_emotion != "(any)":
                    filters["psych_vector"] = search_emotion

                with _gc() as search_cursor:
                    search_results = hybrid_search(search_cursor, search_query, filters=filters, top_k=15)

                if search_results:
                    results_df = pd.DataFrame(search_results)
                    st.success(f"Found {len(search_results)} matching narratives")
                    display_cols = [
                        column
                        for column in ["label", "risk_level", "nti_score", "post_count", "platforms", "score", "id"]
                        if column in results_df.columns
                    ]
                    st.dataframe(results_df[display_cols], use_container_width=True)
                else:
                    st.info("No matching narratives found.")
            except Exception as search_exc:
                st.info(f"Search unavailable: {search_exc}")

        st.caption("Emerging narratives - new ontology activity in the past 24 hours:")
        try:
            from app.ontology.semantic_query import get_emerging_narratives
            from app.storage.database import get_cursor as _gc

            with _gc() as emerging_cursor:
                emerging = get_emerging_narratives(emerging_cursor, hours=24, limit=10)
            if emerging:
                emerging_df = pd.DataFrame(emerging)
                emerging_cols = [
                    column for column in ["label", "risk_level", "nti_score", "post_count"] if column in emerging_df.columns
                ]
                st.dataframe(
                    emerging_df[emerging_cols] if emerging_cols else emerging_df,
                    use_container_width=True,
                )
            else:
                st.info("No new narrative activity in the past 24 hours.")
        except Exception as emerging_exc:
            st.info(f"Emerging narratives unavailable: {emerging_exc}")
    except Exception as ontology_exc:
        st.info(f"Ontology search unavailable: {ontology_exc}")
