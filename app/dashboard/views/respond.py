from __future__ import annotations

import json

import pandas as pd
import plotly.express as px
import streamlit as st

from app.dashboard import common as dashboard_common
from app.dashboard import data as dashboard_data


def render_workspace(*, selected_narrative, approval_items, recent_deployments):
    st.subheader("Response Workspace")
    if not selected_narrative:
        st.info("Select a narrative in the sidebar to focus approval and deployment decisions.")
        return

    selected_label = selected_narrative.get("parsed_label") or {}
    selected_pending = [
        item for item in approval_items
        if str(item.get("narrative_id")) == str(selected_narrative.get("id"))
    ]
    selected_deployments = [
        row for row in recent_deployments
        if str(row.get("narrative_id")) == str(selected_narrative.get("id"))
    ]
    try:
        from app.response.content_generator import get_formats_for_narrative
        from app.deployment.deployment_engine import DeploymentEngine
        from app.services.response_catalog import get_response_catalog
        from app.services.research_pack_builder import build_research_pack
        from app.services.response_runs import (
            create_response_run,
            get_response_stage_registry,
            list_response_runs,
            request_stage_rewrite,
        )
        from app.services.response_components import (
            assemble_response_components,
            export_response_build_trace,
            list_response_components,
            materialize_final_asset,
            rewrite_response_component,
            synthesize_components_from_run,
        )
        from app.services.response_learning import get_narrative_response_learnings

        selected_formats = get_formats_for_narrative(selected_narrative.get("id"))
        preflight = DeploymentEngine().preflight(
            narrative_id=selected_narrative.get("id"),
            skip_approval_check=True,
        )
        response_catalog = get_response_catalog()
        research_pack = build_research_pack(selected_narrative.get("id"))
        response_runs = list_response_runs(selected_narrative.get("id"), limit=5)
        stage_registry = get_response_stage_registry()
        response_components = list_response_components(response_runs[0].get("id")) if response_runs else []
        build_trace = export_response_build_trace(response_runs[0].get("id")) if response_runs else {}
        response_learnings = get_narrative_response_learnings(selected_narrative.get("id"))
    except Exception:
        selected_formats = []
        preflight = {}
        response_catalog = {}
        research_pack = {}
        response_runs = []
        stage_registry = {}
        response_components = []
        build_trace = {}
        response_learnings = {}

    action_channels = dashboard_data.load_deployment_channels()
    ready_channels = [channel for channel in action_channels if channel.get("ready")]
    blockers = []
    if not selected_pending:
        blockers.append("No pending assets available for review")
    if not ready_channels:
        blockers.append("No deployment channels are currently ready")

    ax1, ax2, ax3, ax4 = st.columns(4)
    ax1.metric("Narrative", selected_narrative.get("id"))
    ax2.metric("Risk", selected_narrative.get("risk_level", "LOW"))
    ax3.metric("Pending Assets", len(selected_pending))
    ax4.metric("Deployments", len(selected_deployments))
    st.markdown(
        f"**Recommended response strategy:** {selected_label.get('recommended_action', 'counter').upper()}"
    )
    st.caption(
        "Review generated assets, verify factual accuracy, confirm policy readiness, "
        "then approve only the formats that are channel-fit."
    )
    rx1, rx2, rx3 = st.columns(3)
    rx1.metric("Ready Channels", len(ready_channels))
    rx2.metric("Policy State", "Visible review required")
    rx3.metric("Audit", "Every action logged")
    if ready_channels:
        st.caption(
            "Deployment readiness: "
            + ", ".join(channel.get("name", channel.get("channel", "?")) for channel in ready_channels[:6])
        )
    if blockers:
        st.warning("Deployment blockers: " + " | ".join(blockers))
    else:
        st.success("No immediate blockers detected for response review and controlled deployment.")
    st.info(
        "Workflow guidance: review the selected narrative's assets first. "
        "Approve or request edits here, then move to Measure after deployment activity appears."
    )

    if research_pack:
        with st.expander("Research Pack", expanded=False):
            rp_narrative = research_pack.get("narrative") or {}
            rp_strategy = research_pack.get("response_strategy") or {}
            rp_evidence = research_pack.get("evidence") or {}
            rp_history = research_pack.get("response_history") or {}
            rp_priority = research_pack.get("priority") or {}
            rp_signals = research_pack.get("audience_signals") or {}

            rp1, rp2, rp3, rp4 = st.columns(4)
            rp1.metric("Narrative", rp_narrative.get("id"))
            rp2.metric("Risk", rp_narrative.get("risk_level", "LOW"))
            rp3.metric("Strategy", rp_strategy.get("strategy_id", "rebuttal"))
            rp4.metric("Prior Deployments", rp_history.get("deployment_count", 0))

            st.markdown(
                f"**Research framing:** {rp_narrative.get('description') or 'No structured summary available.'}"
            )
            st.caption(
                f"Why this strategy: {rp_strategy.get('why_this_strategy', 'Use analyst review to confirm framing.')}"
            )

            rs1, rs2 = st.columns(2)
            with rs1:
                st.markdown("**Grounding set**")
                for item in (rp_evidence.get("evidence_samples") or [])[:5]:
                    st.write(f"- {str(item)[:220]}")
                provenance = ((rp_evidence.get("provenance") or {}).get("summary") or {})
                if provenance:
                    st.caption(
                        "Provenance: "
                        f"{provenance.get('edge_count', 0)} lineage edges | "
                        f"Operations: {', '.join(provenance.get('operations') or []) or 'n/a'}"
                    )
            with rs2:
                st.markdown("**Priority and operator guidance**")
                st.write(rp_priority.get("explanation") or "Priority explanation unavailable.")
                for step in research_pack.get("operator_guidance") or []:
                    st.write(f"- {step}")

            signal_cols = st.columns(2)
            with signal_cols[0]:
                st.markdown("**Audience signals**")
                for claim in (rp_signals.get("recurring_claims") or [])[:4]:
                    st.write(f"- {str(claim)[:180]}")
            with signal_cols[1]:
                st.markdown("**Risk terms / pain points**")
                for item in (rp_signals.get("pain_points") or [])[:4]:
                    st.write(f"- {item}")

            if rp_history:
                st.caption(
                    f"Prior reach: {rp_history.get('total_reach', 0):,} | "
                    f"Prior engagements: {rp_history.get('total_engagements', 0):,} | "
                    f"Channels used: {', '.join(rp_history.get('channels_used') or []) or 'none'}"
                )
            learned_strategy = ((research_pack.get("response_strategy") or {}).get("learned_recommendation") or {})
            if learned_strategy.get("strategy_id"):
                st.caption(
                    f"Learned strategy recommendation: {learned_strategy.get('strategy_id')} "
                    f"({learned_strategy.get('confidence', 'LOW')} confidence)"
                )

    with st.expander("Response Run Orchestration", expanded=False):
        contract_rows = stage_registry.get("stages") or []
        if contract_rows:
            st.caption(
                "Pipeline policy: stages must execute in order, completed stages must satisfy required outputs, "
                "and each stage has a bounded retry budget."
            )
            st.dataframe(
                pd.DataFrame(contract_rows)[
                    ["stage_order", "stage_name", "max_retries", "required_output_keys", "description"]
                ],
                use_container_width=True,
                hide_index=True,
            )

        if st.button("Start Response Run", key=f"start_response_run_{selected_narrative.get('id')}", type="primary"):
            try:
                strategy_id = ((research_pack.get("response_strategy") or {}).get("strategy_id") or "rebuttal")
                create_response_run(
                    selected_narrative.get("id"),
                    initiated_by="dashboard",
                    strategy_id=strategy_id,
                    mission_type="narrative_response",
                    context={"source": "respond_workspace"},
                )
                st.success("Response run started.")
                st.cache_data.clear()
                st.rerun()
            except Exception as run_exc:
                st.error(f"Failed to start response run: {run_exc}")

        if response_runs:
            latest_run = response_runs[0]
            rr1, rr2, rr3, rr4 = st.columns(4)
            rr1.metric("Latest Run", latest_run.get("id"))
            rr2.metric("Status", latest_run.get("run_status", "UNKNOWN"))
            rr3.metric("Current Stage", latest_run.get("current_stage", "research_pack"))
            rr4.metric("Stages", latest_run.get("summary", {}).get("stage_count", 0))
            stage_rows = []
            for run in response_runs:
                for stage in run.get("stages", [])[:8]:
                    evaluation = stage.get("evaluation") or {}
                    diagnosis = stage.get("diagnosis") or {}
                    stage_rows.append(
                        {
                            "Run": run.get("id"),
                            "Stage": stage.get("stage_name"),
                            "Status": stage.get("stage_status"),
                            "Attempt": stage.get("attempt_number"),
                            "Verdict": evaluation.get("manager_verdict") or "-",
                            "Next Action": evaluation.get("next_action") or diagnosis.get("rewrite_target") or "-",
                            "Actor": stage.get("actor_id"),
                            "Started": str(stage.get("started_at") or "")[:19],
                        }
                    )
            if stage_rows:
                st.dataframe(pd.DataFrame(stage_rows), use_container_width=True, hide_index=True)

            latest_evaluation_gate = next(
                (
                    stage
                    for stage in reversed(latest_run.get("stages", []))
                    if stage.get("stage_name") == "evaluation_gate"
                ),
                None,
            )
            if latest_evaluation_gate:
                verdict = ((latest_evaluation_gate.get("evaluation") or {}).get("manager_verdict") or "UNKNOWN")
                diagnosis = latest_evaluation_gate.get("diagnosis") or {}
                st.caption(f"Latest manager verdict: {verdict}")
                if verdict == "REWRITE" and diagnosis.get("rewrite_target"):
                    st.warning(
                        "Rewrite requested for "
                        f"{diagnosis.get('rewrite_target')} "
                        f"because: {', '.join(diagnosis.get('reason_codes') or ['unspecified'])}"
                    )
                    if st.button(
                        "Open Rewrite Attempt",
                        key=f"rewrite_run_{latest_run.get('id')}_{diagnosis.get('rewrite_target')}",
                    ):
                        try:
                            request_stage_rewrite(
                                latest_run.get("id"),
                                stage_name=diagnosis.get("rewrite_target"),
                                requested_by="dashboard",
                                reason_codes=diagnosis.get("reason_codes") or ["ANALYST_REWRITE"],
                                instruction=diagnosis.get("instruction") or "Retry with stronger evidence and clearer framing.",
                            )
                            st.success("Rewrite attempt opened.")
                            st.cache_data.clear()
                            st.rerun()
                        except Exception as rewrite_exc:
                            st.error(f"Failed to open rewrite attempt: {rewrite_exc}")

            with st.expander("Component Workspace", expanded=False):
                if st.button(
                    "Synthesize Components From Stages",
                    key=f"synth_components_{latest_run.get('id')}",
                ):
                    try:
                        synthesize_components_from_run(latest_run.get("id"), created_by="dashboard")
                        st.success("Components synthesized from completed stage outputs.")
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as synth_exc:
                        st.error(f"Failed to synthesize components: {synth_exc}")

                if response_components:
                    component_rows = []
                    for item in response_components:
                        score = item.get("score") or {}
                        component_rows.append(
                            {
                                "Type": item.get("component_type"),
                                "Key": item.get("component_key"),
                                "Version": item.get("version"),
                                "Stage": item.get("stage_name"),
                                "Score": score.get("overall_score"),
                                "Failures": ", ".join(item.get("failure_reasons") or []),
                                "Preview": str(item.get("content") or "")[:120],
                            }
                        )
                    st.dataframe(pd.DataFrame(component_rows), use_container_width=True, hide_index=True)
                    selected_component_id = st.selectbox(
                        "Select component to rewrite",
                        options=[item.get("id") for item in response_components],
                        format_func=lambda cid: next(
                            (
                                f"{row.get('component_type')}::{row.get('component_key')} v{row.get('version')}"
                                for row in response_components
                                if row.get("id") == cid
                            ),
                            str(cid),
                        ),
                        key=f"component_rewrite_selector_{latest_run.get('id')}",
                    )
                    selected_component = next(
                        (item for item in response_components if item.get("id") == selected_component_id),
                        None,
                    )
                    rewritten_content = st.text_area(
                        "Rewrite selected component",
                        value=str((selected_component or {}).get("content") or ""),
                        height=120,
                        key=f"component_rewrite_content_{latest_run.get('id')}",
                    )
                    if st.button(
                        "Save Component Rewrite",
                        key=f"save_component_rewrite_{latest_run.get('id')}",
                    ):
                        try:
                            rewrite_response_component(
                                int(selected_component_id),
                                rewritten_by="dashboard",
                                updated_content=rewritten_content,
                                reason_codes=["MANUAL_COMPONENT_REWRITE"],
                                instruction="Analyst-targeted component rewrite from dashboard.",
                            )
                            st.success("Component rewrite saved.")
                            st.cache_data.clear()
                            st.rerun()
                        except Exception as component_rewrite_exc:
                            st.error(f"Failed to rewrite component: {component_rewrite_exc}")

                    if st.button(
                        "Assemble Component Package",
                        key=f"assemble_components_{latest_run.get('id')}",
                        type="secondary",
                    ):
                        try:
                            assembled = assemble_response_components(
                                latest_run.get("id"),
                                assembled_by="dashboard",
                                format_type="statement",
                            )
                            st.success("Component package assembled.")
                            st.text_area(
                                "Assembled package",
                                assembled.get("content", ""),
                                height=220,
                                key=f"assembled_preview_{latest_run.get('id')}",
                            )
                        except Exception as assemble_exc:
                            st.error(f"Failed to assemble package: {assemble_exc}")

                    if st.button(
                        "Materialize Final Asset",
                        key=f"materialize_final_asset_{latest_run.get('id')}",
                        type="primary",
                    ):
                        try:
                            materialized = materialize_final_asset(
                                latest_run.get("id"),
                                materialized_by="dashboard",
                                format_type="statement",
                            )
                            st.success(
                                f"Final asset materialized as response #{materialized.get('response_id')} "
                                f"and format #{materialized.get('format_id')}."
                            )
                            st.cache_data.clear()
                            st.rerun()
                        except Exception as materialize_exc:
                            st.error(f"Failed to materialize final asset: {materialize_exc}")
                else:
                    st.caption(
                        "No hook/body/CTA components stored yet. Synthesize from completed stages to open component review."
                    )

                if build_trace:
                    summary = build_trace.get("summary") or {}
                    st.caption(
                        f"Build trace: {summary.get('stage_count', 0)} stages | "
                        f"{summary.get('component_count', 0)} components | "
                        f"{summary.get('deployment_count', 0)} deployments linked"
                    )
            with st.expander("Response Learnings", expanded=False):
                recommended = response_learnings.get("recommended_strategy") or {}
                if recommended.get("strategy_id"):
                    st.markdown(
                        f"**Recommended learned strategy:** {recommended.get('strategy_id')} "
                        f"({recommended.get('confidence', 'LOW')} confidence)"
                    )
                    st.caption(recommended.get("reason"))
                profiles = response_learnings.get("strategy_profiles") or []
                if profiles:
                    st.dataframe(pd.DataFrame(profiles), use_container_width=True, hide_index=True)
                else:
                    st.caption("No measured response learnings available yet for this narrative.")
        else:
            st.caption(
                "No response runs recorded yet. Start one to create a durable build trace for staged generation and review."
            )

    if selected_formats:
        fmt_df = pd.DataFrame(selected_formats)
        fmt_summary = (
            fmt_df.groupby("format_type").size().reset_index(name="count").sort_values(["count", "format_type"], ascending=[False, True])
        )
        st.markdown("**Asset package summary**")
        fs1, fs2 = st.columns([1, 3])
        fs1.metric("Formats Generated", len(selected_formats))
        fs2.dataframe(fmt_summary, use_container_width=True, hide_index=True)
        with st.expander("Deployment Plan", expanded=False):
            st.write("**Narrative:**", selected_narrative.get("narrative_title"))
            st.write("**Strategy:**", selected_label.get("recommended_action", "counter"))
            strategy_template = preflight.get("strategy_template") or {}
            if strategy_template:
                st.write("**Strategy objective:**", strategy_template.get("objective"))
                st.write("**Tone profile:**", strategy_template.get("tone_profile"))
                st.write("**Best for:**", strategy_template.get("best_for"))
            st.write(
                "**Ready channels:**",
                ", ".join(channel.get("name", channel.get("channel", "?")) for channel in ready_channels)
                if ready_channels else "None",
            )
            policy_checks = preflight.get("policy_checks") or []
            if policy_checks:
                allowed = [check for check in policy_checks if check.get("allow")]
                denied = [check for check in policy_checks if not check.get("allow")]
                st.write(
                    "**Policy evaluation:**",
                    f"{len(allowed)} allowed / {len(denied)} denied",
                )
                for check in policy_checks[:8]:
                    st.write(
                        f"- Format {check.get('format_id')}: "
                        f"{'ALLOW' if check.get('allow') else 'DENY'} | "
                        f"{check.get('reason')} | policy={check.get('policy_id') or 'default'}"
                    )
            st.write("**Planned asset types:**", ", ".join(fmt_summary["format_type"].tolist()))
            channel_fit = preflight.get("channel_fit") or []
            if channel_fit:
                st.write("**Channel fit recommendations:**")
                for fit in channel_fit[:8]:
                    st.write(
                        f"- {fit.get('format_type')}: "
                        f"{', '.join(fit.get('ready_recommended_channels') or fit.get('recommended_channels') or []) or 'manual review'}"
                    )
            st.caption(
                "Use the approval controls below to move selected assets into deployment. "
                "This plan updates from the current selected narrative and currently ready channels."
            )
        with st.expander("Response Asset Catalog", expanded=False):
            formats = response_catalog.get("formats") or []
            strategies = response_catalog.get("strategy_templates") or []
            if formats:
                st.markdown("**Supported asset types**")
                st.dataframe(pd.DataFrame(formats), use_container_width=True, hide_index=True)
            if strategies:
                st.markdown("**Strategy templates**")
                st.dataframe(pd.DataFrame(strategies), use_container_width=True, hide_index=True)
    else:
        dashboard_common.render_empty_state(
            "No generated asset package found yet for the selected narrative.",
            last_update=selected_narrative.get("created_at"),
            next_action="Confirm generation has run, or wait for the narrative to reach the response stage.",
        )


def render_approval_queue(*, selected_narrative, approval_items, approval_stats):
    st.subheader("Approval Queue")
    st.caption("Generated counter-narrative content awaiting analyst review. CRITICAL and HIGH are prioritised.")
    try:
        pending, aq_stats = approval_items, approval_stats
        aq1, aq2, aq3, aq4 = st.columns(4)
        aq1.metric("Pending", aq_stats.get("PENDING", 0))
        aq2.metric("Approved", aq_stats.get("APPROVED", 0))
        aq3.metric("Rejected", aq_stats.get("REJECTED", 0))
        aq4.metric("Edit Requested", aq_stats.get("EDIT_REQUESTED", 0))

        show_selected_only = False
        if selected_narrative:
            show_selected_only = st.toggle(
                "Show selected narrative only",
                value=True,
                key="respond_selected_only",
            )
            if show_selected_only:
                pending = [
                    item for item in pending
                    if str(item.get("narrative_id")) == str(selected_narrative.get("id"))
                ]
            else:
                pending = sorted(
                    pending,
                    key=lambda item: str(item.get("narrative_id")) != str(selected_narrative.get("id")),
                )

        if pending:
            st.subheader(f"{len(pending)} items awaiting approval")
            for fmt_idx, fmt in enumerate(pending[:10]):
                fmt_id = fmt.get("id")
                fmt_type = fmt.get("format_type", "unknown")
                fmt_risk = fmt.get("risk_level", "LOW")
                fmt_nid = fmt.get("narrative_id")
                fmt_content = fmt.get("content", "")
                fmt_score = fmt.get("quality_score")
                lbl_tag = dashboard_common.TIER_LABELS.get(fmt_risk, "[?]")
                exp_label = f"{lbl_tag} {fmt_type} - Narrative {fmt_nid} (#{fmt_id})"

                with st.expander(exp_label, expanded=(fmt_risk in ("CRITICAL", "HIGH"))):
                    st.text_area(
                        "Content preview",
                        fmt_content[:500] + ("..." if len(fmt_content) > 500 else ""),
                        height=100,
                        disabled=True,
                        key=f"preview_{fmt_idx}_{fmt_id}",
                    )
                    if fmt_score:
                        st.caption(
                            f"Quality score: {fmt_score:.2f} ({dashboard_common.asset_quality_label(fmt_score)})"
                        )
                    try:
                        generation_trace = json.loads(fmt.get("generation_trace_json") or "{}")
                    except Exception:
                        generation_trace = {}
                    try:
                        from app.services.response_evaluation import evaluate_response_asset

                        evaluation = evaluate_response_asset(fmt_id)
                    except Exception:
                        evaluation = {}
                    run_model_verification = st.button(
                        "Run Model Verification",
                        key=f"verify_{fmt_idx}_{fmt_id}",
                    )
                    if run_model_verification:
                        try:
                            from app.services.response_evaluation import evaluate_response_asset

                            evaluation = evaluate_response_asset(
                                fmt_id,
                                include_model_verification=True,
                            )
                        except Exception as verify_exc:
                            st.warning(f"Model verification unavailable: {verify_exc}")
                    st.caption(
                        f"Factual review: {fmt.get('factual_review_status', 'PENDING_REVIEW')} | "
                        f"Strategy: {fmt.get('strategy_id', 'rebuttal')}"
                    )
                    if fmt.get("factual_review_notes"):
                        st.write(f"- Review note: {fmt.get('factual_review_notes')}")

                    rec_action, rec_reason = dashboard_common.approval_recommendation(fmt)
                    guid1, guid2 = st.columns(2)
                    with guid1:
                        st.markdown("**Review checklist**")
                        st.write("- Verify factual accuracy")
                        st.write("- Check tone and escalation fit")
                        st.write("- Confirm this format matches the intended channel")
                    with guid2:
                        st.markdown("**Decision guidance**")
                        st.write(f"- Recommendation: {rec_action}")
                        st.write(f"- Reason: {rec_reason}")
                        st.write(f"- Channel fit: {dashboard_common.channel_fit_guidance(fmt_type)}")
                        st.write(
                            f"- Decision source: {'human review required' if fmt.get('approval_status') == 'PENDING' else 'system generated'}"
                        )
                        if generation_trace:
                            st.write(
                                f"- Generated by: {generation_trace.get('model', 'unknown_model')} | "
                                f"Tone profile: {generation_trace.get('tone_profile_id', 'default')}"
                            )
                            st.write(
                                f"- Hallucination risk: {generation_trace.get('hallucination_risk', 'UNKNOWN')} | "
                                f"Grounding samples: {generation_trace.get('source_grounding', {}).get('post_sample_count', 0)}"
                            )
                            safety_warnings = generation_trace.get("safety_warnings") or []
                            if safety_warnings:
                                st.write(
                                    "- Safety warnings: "
                                    + ", ".join(str(item) for item in safety_warnings)
                                )
                        if evaluation:
                            st.write(
                                f"- Grounding score: {evaluation.get('grounding_score', 0):.2f} | "
                                f"Review guidance: {evaluation.get('review_guidance', 'Standard analyst review')}"
                            )
                            lineage = evaluation.get("lineage") or {}
                            st.write(
                                f"- Lineage edges: {lineage.get('edge_count', 0)} | "
                                f"Source types: {', '.join(lineage.get('source_types') or ['unknown'])}"
                            )
                            model_verification = evaluation.get("model_verification") or {}
                            if model_verification:
                                if model_verification.get("available"):
                                    st.write(
                                        f"- Model verification: {model_verification.get('verdict')} | "
                                        f"Confidence: {model_verification.get('confidence')}"
                                    )
                                    if model_verification.get("rationale"):
                                        st.write(f"- Model rationale: {model_verification.get('rationale')}")
                                    if model_verification.get("evidence_gap"):
                                        st.write(f"- Evidence gap: {model_verification.get('evidence_gap')}")
                                    unsupported = model_verification.get("unsupported_claims") or []
                                    if unsupported:
                                        st.write("- Unsupported claims: " + "; ".join(unsupported))
                                else:
                                    st.write(
                                        f"- Model verification unavailable: "
                                        f"{model_verification.get('reason') or model_verification.get('status', 'unknown')}"
                                    )
                        if fmt.get("latest_reviewer"):
                            st.write(
                                f"- Last review: {fmt.get('latest_review_action', 'UNKNOWN')} by "
                                f"{fmt.get('latest_reviewer')} at {fmt.get('latest_reviewed_at')}"
                            )
                        else:
                            st.write("- Last review: not yet reviewed by a human analyst")

                    st.caption(
                        "Policy state: visible human review required before deployment | "
                        "Decision markers: system-generated content + human approval actions | "
                        "Audit state: approval actions are recorded with analyst_id=dashboard"
                    )

                    try:
                        from app.services.approval_queue import get_approval_history

                        history = get_approval_history(fmt_id)
                    except Exception:
                        history = []
                    if history:
                        with st.expander("Review History", expanded=False):
                            st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True)

                    b1, b2, b3 = st.columns(3)
                    with b1:
                        if st.button("Approve", key=f"approve_{fmt_idx}_{fmt_id}", type="primary"):
                            try:
                                from app.services.approval_queue import approve_format

                                if approve_format(fmt_id, analyst_id="dashboard"):
                                    st.success("Approved")
                                    st.cache_data.clear()
                                    st.rerun()
                            except Exception as approve_exc:
                                st.error(f"Failed: {approve_exc}")
                    with b2:
                        if st.button("Reject", key=f"reject_{fmt_idx}_{fmt_id}"):
                            try:
                                from app.services.approval_queue import reject_format

                                if reject_format(fmt_id, analyst_id="dashboard", reason="Rejected via dashboard"):
                                    st.warning("Rejected")
                                    st.cache_data.clear()
                                    st.rerun()
                            except Exception as reject_exc:
                                st.error(f"Failed: {reject_exc}")
                    with b3:
                        if st.button("Request Edit", key=f"edit_{fmt_idx}_{fmt_id}"):
                            try:
                                from app.services.approval_queue import request_edit

                                if request_edit(fmt_id, analyst_id="dashboard", edit_note="Edit requested via dashboard"):
                                    st.info("Edit requested")
                                    st.cache_data.clear()
                                    st.rerun()
                            except Exception as edit_exc:
                                st.error(f"Failed: {edit_exc}")
        else:
            if selected_narrative and show_selected_only:
                dashboard_common.render_empty_state(
                    "No pending approvals for the selected narrative.",
                    last_update=selected_narrative.get("created_at"),
                    next_action="Expand to the global queue, or confirm that generation and approval workflow have already completed.",
                )
            else:
                st.success("No pending approvals - queue is clear.")
    except Exception as approval_exc:
        st.info(f"Approval queue unavailable: {approval_exc}")


def render_deployment_status(*, selected_narrative, recent_deployments):
    st.subheader("Deployment Status")
    st.caption("Channel readiness and deployment audit trail")
    try:
        channels = dashboard_data.load_deployment_channels()
        deployments = list(recent_deployments)
        dead_letters = dashboard_data.load_recent_dead_letters(limit=10)
        audit_events = dashboard_data.load_recent_audit_events(limit=25)

        if channels:
            st.caption("Channel Health")
            ch_cols = st.columns(max(1, len(channels)))
            for col, channel in zip(ch_cols, channels):
                ready = channel.get("ready", False)
                col.metric(
                    channel.get("name", channel.get("channel", "?")),
                    "Ready" if ready else "Offline",
                    delta=f"{channel.get('rate_limit_rpm', 0)} rpm" if ready else "not configured",
                    delta_color="off" if ready else "inverse",
                )

        retry_exposed = sum(int(row.get("retry_count") or 0) for row in deployments)
        failed_count = sum(1 for row in deployments if row.get("normalized_status") == "failed")
        dead_letter_count = sum(
            1 for row in dead_letters if str(row.get("stage", "")).startswith("deploy:")
        )
        dx1, dx2, dx3 = st.columns(3)
        dx1.metric("Retries Observed", retry_exposed)
        dx2.metric("Failed Deployments", failed_count)
        dx3.metric("Deploy Dead Letters", dead_letter_count)

        if selected_narrative:
            show_selected_deployments = st.toggle(
                "Show selected narrative deployments only",
                value=True,
                key="deploy_selected_only",
            )
            if show_selected_deployments:
                deployments = [
                    row for row in deployments
                    if str(row.get("narrative_id")) == str(selected_narrative.get("id"))
                ]
            else:
                deployments = sorted(
                    deployments,
                    key=lambda row: str(row.get("narrative_id")) != str(selected_narrative.get("id")),
                )

        if deployments:
            dep_df = pd.DataFrame(deployments)
            display_cols = [
                column
                for column in [
                    "narrative_id",
                    "channel",
                    "deployment_status",
                    "normalized_status",
                    "retry_count",
                    "reach_estimate",
                    "deployed_at",
                    "post_url",
                    "error_message",
                ]
                if column in dep_df.columns
            ]
            st.dataframe(dep_df[display_cols], use_container_width=True)
            if "channel" in dep_df.columns and "normalized_status" in dep_df.columns:
                dep_sum = dep_df.groupby(["channel", "normalized_status"]).size().reset_index(name="count")
                st.plotly_chart(
                    px.bar(
                        dep_sum,
                        x="channel",
                        y="count",
                        color="normalized_status",
                        title="Deployments by Channel & Status",
                        color_discrete_map={
                            "delivered": "#22c55e",
                            "failed": "#dc2626",
                            "pending": "#eab308",
                            "dead_letter": "#6b7280",
                            "measured": "#0ea5e9",
                        },
                    ),
                    use_container_width=True,
                )
            proof_rows = []
            for row in deployments:
                delivery_proof = row.get("delivery_proof") or {}
                if delivery_proof:
                    proof_rows.append(
                        {
                            "Narrative": row.get("narrative_id"),
                            "Channel": row.get("channel"),
                            "Proof Keys": ", ".join(sorted(delivery_proof.keys())[:5]),
                            "Post URL": row.get("post_url") or "-",
                        }
                    )
            if proof_rows:
                with st.expander("Channel Delivery Proof", expanded=False):
                    st.dataframe(pd.DataFrame(proof_rows), use_container_width=True, hide_index=True)
        else:
            if selected_narrative:
                dashboard_common.render_empty_state(
                    "No deployments recorded for the selected narrative yet.",
                    last_update=selected_narrative.get("created_at"),
                    next_action="Approve content above or confirm channel readiness and credentials.",
                )
            else:
                st.info("No deployments yet - approve content above to trigger deployment.")

        deploy_audit = [
            row for row in audit_events
            if str(row.get("action")) == "deploy_response"
        ]
        if deploy_audit:
            with st.expander("Deployment Audit Events", expanded=False):
                st.dataframe(pd.DataFrame(deploy_audit), use_container_width=True, hide_index=True)

        deploy_dead_letters = [
            row for row in dead_letters
            if str(row.get("stage", "")).startswith("deploy:")
        ]
        if deploy_dead_letters:
            with st.expander("Deployment Dead Letters", expanded=False):
                st.dataframe(pd.DataFrame(deploy_dead_letters), use_container_width=True, hide_index=True)
    except Exception as deployment_exc:
        st.info(f"Deployment data unavailable: {deployment_exc}")


def render_ab_testing(*, selected_narrative, stored_narratives):
    st.subheader("A/B Testing")
    st.caption("Compare two counter-narrative variants. Winner determined by velocity delta and engagement rate.")
    try:
        if stored_narratives:
            ab_options = {
                dashboard_common.narrative_option_label(row, max_len=60): row.get("id")
                for row in stored_narratives[:30]
            }
            default_index = 0
            if selected_narrative:
                ab_values = list(ab_options.values())
                try:
                    default_index = next(
                        index
                        for index, value in enumerate(ab_values)
                        if str(value) == str(selected_narrative.get("id"))
                    )
                except StopIteration:
                    default_index = 0
            selected_label = st.selectbox(
                "Select narrative for A/B tests",
                list(ab_options.keys()),
                index=default_index,
                key="ab_narrative_sel",
            )
            selected_narrative_id = ab_options[selected_label]
            try:
                from app.services.ab_testing import compute_winner, get_test_summary, list_tests, record_result

                ab_tests = list_tests(selected_narrative_id)
                if ab_tests:
                    st.subheader(f"{len(ab_tests)} Test(s)")
                    for ab_test in ab_tests:
                        test_id = ab_test["test_id"]
                        with st.expander(
                            f"Test {test_id[:8]}... - {str(ab_test.get('created_at', ''))[:16]}",
                            expanded=False,
                        ):
                            summary = get_test_summary(test_id)
                            assignments = summary.get("assignments", [])
                            as1, as2 = st.columns(2)
                            for assignment in assignments:
                                container = as1 if assignment.get("variant") == "A" else as2
                                container.markdown(
                                    f"**Variant {assignment['variant']}:** "
                                    f"{assignment.get('format_type', '?')} to {assignment.get('channel', '?')}"
                                )

                            if st.button("Compute Winner", key=f"ab_winner_{test_id[:8]}"):
                                with st.spinner("Computing..."):
                                    winner_result = compute_winner(test_id)
                                    winner = winner_result.get("winner", "?")
                                    confidence = winner_result.get("confidence", "LOW")
                                    if winner in ("A", "B"):
                                        st.success(
                                            f"Winner: Variant {winner} "
                                            f"({confidence} confidence, metric: {winner_result.get('metric_used', '?')})"
                                        )
                                    elif winner == "TIE":
                                        st.info("Result: TIE - no significant difference.")
                                    else:
                                        st.warning(f"Insufficient data: {winner_result.get('reason', '')}")

                            with st.form(key=f"ab_result_form_{test_id[:8]}"):
                                st.caption("Record engagement results manually:")
                                result_variant = st.selectbox("Variant", ["A", "B"], key=f"rv_{test_id[:8]}")
                                impressions = st.number_input("Impressions", min_value=0, value=0, key=f"ri_{test_id[:8]}")
                                engagements = st.number_input("Engagements", min_value=0, value=0, key=f"re_{test_id[:8]}")
                                shares = st.number_input("Shares", min_value=0, value=0, key=f"rs_{test_id[:8]}")
                                if st.form_submit_button("Save Result"):
                                    try:
                                        record_result(
                                            test_id,
                                            result_variant,
                                            impressions=impressions,
                                            engagements=engagements,
                                            shares=shares,
                                        )
                                        st.success("Result recorded.")
                                    except Exception as record_exc:
                                        st.error(f"Failed: {record_exc}")
                else:
                    st.info(
                        "No A/B tests yet. Tests are created automatically when "
                        "two content variants are deployed to different channels."
                    )
            except Exception as test_exc:
                st.info(f"A/B test data unavailable: {test_exc}")
        else:
            st.info("No narratives in database - run the pipeline first.")
    except Exception as ab_exc:
        st.info(f"A/B testing unavailable: {ab_exc}")
