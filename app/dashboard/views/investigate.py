from __future__ import annotations

import json
import re

import networkx as nx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.dashboard import common as dashboard_common
from app.dashboard import data as dashboard_data
from app.intelligence.narrative_propagation import get_propagation_data
from app.intelligence.narrative_timeline import get_narrative_timeline
from app.intelligence.narrative_velocity import detect_velocity
from app.intelligence.narrative_coordination import detect_coordination
from app.intelligence.narrative_influence import get_influence_scores
from app.intelligence.narrative_campaigns import get_campaign_threat_summary
from app.intelligence.cib_detector import get_cib_flagged_events
from app.ontology.entity_resolver import list_actors
from app.ontology.graph import export_full_graph, get_graph_stats
from app.storage.entity_repository import get_top_entities
from app.services.source_reliability import get_all_reliability


def render_case_file(*, selected_narrative, activity_df):
    selected_posts = []
    matched_event_rows = []
    source_summary = {"sources": [], "platforms": [], "matched_rows": 0, "completeness": 0.0}

    st.subheader("Narrative Case File")
    if not selected_narrative:
        st.info("Select a narrative in the sidebar to investigate it in detail.")
        return {
            "selected_posts": selected_posts,
            "matched_event_rows": matched_event_rows,
            "source_summary": source_summary,
        }

    selected_label = selected_narrative.get("parsed_label") or {}
    try:
        selected_posts = json.loads(selected_narrative.get("posts_json") or "[]")
    except Exception:
        selected_posts = []
    stored_narratives = dashboard_data.load_stored_narratives(limit=40)
    selected_trajectories = [
        row
        for row in dashboard_data.load_narrative_trajectories()
        if str(row.get("narrative_id")) == str(selected_narrative.get("id"))
    ]

    source_summary = dashboard_common.selected_narrative_source_summary(selected_narrative, activity_df)
    if activity_df is not None and not activity_df.empty and selected_posts:
        for post in selected_posts[:20]:
            post = str(post).strip()
            if not post:
                continue
            post_short = post[:120]
            for _, row in activity_df.iterrows():
                title = str(row.get("title", "") or "")
                content = str(row.get("content", "") or "")
                if post_short and (post_short in content or post_short in title):
                    matched_event_rows.append(dict(row))
                    break

    try:
        reliability_rows = get_all_reliability(limit=200)
    except Exception:
        reliability_rows = []
    reliability_lookup = {
        row.get("source"): row for row in (reliability_rows or []) if row.get("source")
    }

    try:
        all_actor_rows = dashboard_data.load_actor_registry(limit=100)
    except Exception:
        all_actor_rows = []

    title_text = str(selected_narrative.get("narrative_title") or "").lower()
    body_text = " ".join(str(post).lower() for post in selected_posts[:10])
    actor_focus = []
    for actor in all_actor_rows:
        name = str(actor.get("canonical_name") or "").strip()
        if not name:
            continue
        name_lower = name.lower()
        if name_lower in title_text or name_lower in body_text:
            actor_focus.append(actor)

    try:
        campaign_summary = get_campaign_threat_summary()
        campaign_focus = []
        title_terms = [term for term in re.split(r"\W+", title_text) if len(term) > 4]
        for campaign in (campaign_summary.get("campaigns", []) or []):
            campaign_text = f"{campaign.get('title', '')} {campaign.get('attribution', '')}".lower()
            if any(term in campaign_text for term in title_terms[:5]):
                campaign_focus.append(campaign)
    except Exception:
        campaign_focus = []

    ix1, ix2, ix3, ix4, ix5 = st.columns(5)
    ix1.metric("Narrative ID", selected_narrative.get("id"))
    ix2.metric("Risk", selected_narrative.get("risk_level", "LOW"))
    ix3.metric("NTI", f"{float(selected_narrative.get('nti_score') or 0):.1f}")
    ix4.metric("Posts", selected_narrative.get("cluster_size", len(selected_posts)))
    ix5.metric("Lifecycle", selected_narrative.get("lifecycle_state", "UNKNOWN"))

    st.markdown(
        f"**Summary:** {selected_label.get('narrative_description') or 'No structured summary available yet.'}"
    )
    st.caption(
        f"Confidence: {float(selected_narrative.get('confidence') or 0):.0%} | "
        f"Freshness: {str(selected_narrative.get('created_at', 'unknown'))[:19]} | "
        f"Recommended action: {selected_label.get('recommended_action', 'counter')}"
    )
    dashboard_common.render_data_status(
        freshness=dashboard_common.format_freshness(selected_narrative.get("created_at")),
        confidence=selected_narrative.get("confidence"),
        completeness=source_summary.get("completeness", 0.0),
        label="Narrative trust",
    )
    try:
        from app.services.narrative_priority import get_priority_explanation

        priority_explanation = get_priority_explanation(selected_narrative.get("id"))
    except Exception:
        priority_explanation = {}

    risk_factors = selected_label.get("risk_factors") or []
    if risk_factors:
        st.markdown("**Why scored high**")
        for factor in risk_factors[:5]:
            st.write(f"- {factor}")
    if priority_explanation:
        with st.expander("Priority Drivers and Escalation Logic", expanded=False):
            st.write(priority_explanation.get("explanation") or "Priority explanation unavailable.")
            escalation = priority_explanation.get("escalation_policy") or {}
            if escalation:
                st.write(
                    f"- Escalation state: {escalation.get('state', 'unknown')} | "
                    f"Operator action: {escalation.get('operator_action', 'review manually')}"
                )
                st.write(f"- Approval urgency: {escalation.get('approval_urgency', 'unknown')}")
            for driver in priority_explanation.get("top_drivers") or []:
                contribution = driver.get("contribution")
                contribution_text = f"{float(contribution):+.1f}" if contribution is not None else "n/a"
                st.write(
                    f"- {driver.get('signal', 'unknown')} | contribution {contribution_text} | "
                    f"confidence {float(driver.get('confidence') or 0):.0%} | "
                    f"{driver.get('description') or 'no description'}"
                )
            missing = priority_explanation.get("missing_signals") or []
            if missing:
                st.write("- Missing signals: " + ", ".join(str(item) for item in missing))

    prov1, prov2 = st.columns(2)
    with prov1:
        st.markdown("**Source provenance**")
        if source_summary.get("sources"):
            for source, count in source_summary["sources"].items():
                rel = reliability_lookup.get(source, {})
                tier = rel.get("reliability_tier")
                st.write(f"- {source}: {count}" + (f" ({tier})" if tier else ""))
        else:
            dashboard_common.render_empty_state(
                "No source provenance could be matched from the current activity frame.",
                last_update=selected_narrative.get("created_at"),
                next_action="Review broader source breakdown below or wait for a fresher ingest cycle.",
            )
    with prov2:
        st.markdown("**Platform distribution**")
        if source_summary.get("platforms"):
            for platform, count in source_summary["platforms"].items():
                st.write(f"- {platform}: {count}")
        else:
            dashboard_common.render_empty_state(
                "No platform matches found for the selected narrative.",
                last_update=selected_narrative.get("created_at"),
                next_action="Use the global platform breakdown for broader context.",
            )

    focus1, focus2 = st.columns(2)
    with focus1:
        st.markdown("**Actor focus**")
        if actor_focus:
            actor_focus_df = pd.DataFrame(actor_focus)
            actor_cols = [
                c for c in ["canonical_name", "risk_tier", "risk_score", "narrative_count", "platforms"]
                if c in actor_focus_df.columns
            ]
            st.dataframe(actor_focus_df[actor_cols], use_container_width=True, hide_index=True)
        else:
            dashboard_common.render_empty_state(
                "No actor records could be confidently linked to the selected narrative yet.",
                last_update=selected_narrative.get("created_at"),
                next_action="Review the broader Actor Registry below or wait for richer actor resolution.",
            )
    with focus2:
        st.markdown("**Campaign linkage**")
        if campaign_focus:
            campaign_df = pd.DataFrame(campaign_focus)
            campaign_cols = [
                c for c in ["campaign_id", "title", "risk_tier", "status", "attribution"]
                if c in campaign_df.columns
            ]
            st.dataframe(campaign_df[campaign_cols], use_container_width=True, hide_index=True)
        else:
            dashboard_common.render_empty_state(
                "No campaign records could be linked to the selected narrative from current matching signals.",
                last_update=selected_narrative.get("created_at"),
                next_action="Use Campaign Attribution below for broader portfolio context.",
            )

    if selected_posts:
        with st.expander("Evidence sample", expanded=False):
            for sample in selected_posts[:5]:
                st.write(f"- {sample[:280]}")

    risk_factors = selected_label.get("risk_factors") or []
    trace_rows = []
    for factor in risk_factors[:5]:
        matched_sample = next(
            (
                sample[:220]
                for sample in selected_posts[:10]
                if any(term and term in str(sample).lower() for term in re.split(r"\W+", str(factor).lower()) if len(term) > 4)
            ),
            selected_posts[0][:220] if selected_posts else "",
        )
        trace_rows.append(
            {
                "Claim / risk factor": factor,
                "Evidence sample": matched_sample or "No direct sample match available",
            }
        )
    if trace_rows:
        with st.expander("Evidence-to-Claim Traceability", expanded=False):
            st.dataframe(pd.DataFrame(trace_rows), use_container_width=True, hide_index=True)

    st.info(
        "Next step: review propagation, actors, and source provenance below. "
        "If the narrative is actionable, move to the Respond view with this same narrative context."
    )

    if matched_event_rows:
        sel_events_df = pd.DataFrame(matched_event_rows)
        if "created_at" in sel_events_df.columns:
            sel_events_df["created_at"] = pd.to_datetime(sel_events_df["created_at"], errors="coerce", utc=True)
            sel_events_df = sel_events_df.dropna(subset=["created_at"])
            if not sel_events_df.empty:
                sel_events_df["hour"] = sel_events_df["created_at"].dt.floor("h")
                sel_hourly = sel_events_df.groupby("hour").size().reset_index(name="events")
                st.plotly_chart(
                    px.line(sel_hourly, x="hour", y="events", markers=True, title="Selected Narrative Evidence Timeline"),
                    use_container_width=True,
                )

    chronology_rows = []
    for row in matched_event_rows[:20]:
        chronology_rows.append(
            {
                "time": str(row.get("created_at") or "")[:19],
                "type": "evidence_event",
                "detail": str(row.get("title") or row.get("content") or "")[:140],
            }
        )
    for snap in selected_trajectories:
        chronology_rows.append(
            {
                "time": str(snap.get("recorded_at") or "")[:19],
                "type": f"trajectory_{snap.get('snapshot_type')}",
                "detail": (
                    f"NTI {snap.get('nti_score', '?')} | "
                    f"tier {snap.get('nti_tier', '?')} | "
                    f"velocity {snap.get('velocity', '?')}"
                ),
            }
        )
    if chronology_rows:
        chronology_df = pd.DataFrame(chronology_rows).sort_values("time")
        with st.expander("Narrative Chronology and Inflection Markers", expanded=False):
            st.dataframe(chronology_df, use_container_width=True, hide_index=True)

    related_rows = []
    selected_terms = {
        term
        for term in re.split(r"\W+", f"{selected_narrative.get('narrative_title', '')} {selected_narrative.get('narrative_description', '')}".lower())
        if len(term) > 4
    }
    for narrative in stored_narratives:
        if str(narrative.get("id")) == str(selected_narrative.get("id")):
            continue
        other_text = f"{narrative.get('narrative_title', '')} {narrative.get('narrative_description', '')}".lower()
        overlap = sorted(term for term in selected_terms if term in other_text)
        if overlap:
            related_rows.append(
                {
                    "Narrative ID": narrative.get("id"),
                    "Title": narrative.get("narrative_title"),
                    "Risk": narrative.get("risk_level"),
                    "Shared terms": ", ".join(overlap[:6]),
                }
            )
    if related_rows:
        with st.expander("Related Narratives / Competing Frames", expanded=False):
            st.dataframe(pd.DataFrame(related_rows[:10]), use_container_width=True, hide_index=True)

    try:
        from app.services.investigation_workspace import (
            add_annotation,
            create_snapshot,
            list_annotations,
            list_snapshots,
        )

        with st.expander("Analyst Workspace", expanded=False):
            ws1, ws2 = st.columns(2)
            with ws1:
                with st.form(key=f"annotation_form_{selected_narrative.get('id')}"):
                    annotation_note = st.text_area(
                        "Add case note",
                        height=100,
                        key=f"annotation_note_{selected_narrative.get('id')}",
                    )
                    if st.form_submit_button("Save Annotation"):
                        if annotation_note.strip():
                            add_annotation(selected_narrative.get("id"), "dashboard", annotation_note)
                            st.success("Annotation saved.")
                        else:
                            st.info("Enter a note before saving.")
            with ws2:
                with st.form(key=f"snapshot_form_{selected_narrative.get('id')}"):
                    snapshot_title = st.text_input(
                        "Snapshot title",
                        value=f"Narrative {selected_narrative.get('id')} snapshot",
                        key=f"snapshot_title_{selected_narrative.get('id')}",
                    )
                    if st.form_submit_button("Save Snapshot"):
                        create_snapshot(selected_narrative.get("id"), "dashboard", snapshot_title)
                        st.success("Snapshot saved.")

            annotations = list_annotations(selected_narrative.get("id"), limit=10)
            if annotations:
                st.markdown("**Recent annotations**")
                st.dataframe(pd.DataFrame(annotations), use_container_width=True, hide_index=True)

            snapshots = list_snapshots(selected_narrative.get("id"), limit=5)
            if snapshots:
                st.markdown("**Saved snapshots**")
                snapshot_rows = [
                    {
                        "Title": snap.get("title"),
                        "Analyst": snap.get("analyst_id"),
                        "Created": str(snap.get("created_at") or "")[:19],
                        "Summary": (
                            f"posts={snap.get('summary', {}).get('summary', {}).get('post_count', 0)} | "
                            f"mutations={snap.get('summary', {}).get('summary', {}).get('mutation_count', 0)}"
                        ),
                    }
                    for snap in snapshots
                ]
                st.dataframe(pd.DataFrame(snapshot_rows), use_container_width=True, hide_index=True)
    except Exception as workspace_exc:
        st.caption(f"Analyst workspace unavailable: {workspace_exc}")

    with st.expander("Quick Brief Preview", expanded=False):
        if st.button("Generate Brief Summary", key="investigate_brief_preview"):
            with st.spinner("Building brief preview..."):
                try:
                    from app.intelligence.analyst_brief import generate_brief

                    quick_brief = generate_brief(selected_narrative.get("id"))
                    if isinstance(quick_brief, dict):
                        for key in ["summary", "recommended_action", "risk_level", "top_actors", "top_sources"]:
                            if key in quick_brief and quick_brief.get(key):
                                st.write(f"**{key.replace('_', ' ').title()}:** {quick_brief.get(key)}")
                        st.json(quick_brief)
                    else:
                        st.write(quick_brief)
                except Exception as brief_exc:
                    st.info(f"Brief preview unavailable: {brief_exc}")

    return {
        "selected_posts": selected_posts,
        "matched_event_rows": matched_event_rows,
        "source_summary": source_summary,
    }


def render_sources_and_memory(
    *,
    selected_narrative,
    activity_df,
    matched_event_rows,
    selected_posts,
    source_summary,
    source_breakdown_df,
):
    st.subheader("Recent Event Data")
    if activity_df.empty:
        st.info("No events in database yet - run the pipeline to collect data.")
    else:
        preview_cols = [c for c in ["platform", "source", "title", "content", "created_at"] if c in activity_df.columns]
        if selected_narrative and matched_event_rows:
            st.caption("Showing event evidence matched to the selected narrative.")
            matched_df = pd.DataFrame(matched_event_rows)
            st.dataframe(matched_df[preview_cols].head(20), use_container_width=True)
            dashboard_common.render_data_status(
                freshness=dashboard_common.format_freshness(selected_narrative.get("created_at")),
                completeness=min(1.0, len(matched_event_rows) / max(1, len(selected_posts) or 1)),
                label="Event evidence coverage",
            )
        else:
            if selected_narrative:
                dashboard_common.render_empty_state(
                    "No event rows could be confidently matched to the selected narrative from the current activity frame. Showing latest global event data instead.",
                    last_update=selected_narrative.get("created_at"),
                    next_action="Review source provenance and broader platform breakdown below, or refresh after a newer pipeline run.",
                )
            st.dataframe(activity_df[preview_cols].head(50), use_container_width=True)

    st.divider()

    st.subheader("Platform & Source Breakdown")
    pb1, pb2 = st.columns(2)
    with pb1:
        platform_df = None
        if selected_narrative and matched_event_rows:
            platform_df = pd.DataFrame(matched_event_rows)
            st.caption("Scoped to event evidence matched to the selected narrative.")
        elif not activity_df.empty:
            platform_df = activity_df
        if platform_df is not None and not platform_df.empty and "platform" in platform_df.columns:
            pc = platform_df["platform"].value_counts().reset_index()
            pc.columns = ["platform", "count"]
            st.plotly_chart(
                px.pie(pc, names="platform", values="count", title="Events by Platform", hole=0.35),
                use_container_width=True,
            )
        else:
            st.info("No platform data yet.")
    with pb2:
        if selected_narrative and source_summary.get("sources"):
            src_df = pd.DataFrame([{"source": key, "count": value} for key, value in source_summary["sources"].items()])
            fig_src = px.bar(src_df, x="source", y="count", title="Selected Narrative Sources")
            fig_src.update_layout(xaxis_tickangle=-45)
            st.plotly_chart(fig_src, use_container_width=True)
        elif not source_breakdown_df.empty:
            fig_src = px.bar(
                source_breakdown_df,
                x=source_breakdown_df.columns[0],
                y=source_breakdown_df.columns[1],
                title="Top Sources by Volume",
            )
            fig_src.update_layout(xaxis_tickangle=-45)
            st.plotly_chart(fig_src, use_container_width=True)
        else:
            st.info("No source breakdown yet.")

    st.divider()

    st.subheader("Source Reliability Scorecard")
    try:
        rel_data = get_all_reliability(limit=50)
        if rel_data:
            rel_df = pd.DataFrame(rel_data)
            if "reliability_tier" in rel_df.columns:
                tiers = rel_df["reliability_tier"].value_counts().to_dict()
            else:
                tiers = {}
            rs1, rs2, rs3, rs4 = st.columns(4)
            rs1.metric("HIGH", tiers.get("HIGH", 0))
            rs2.metric("MEDIUM", tiers.get("MEDIUM", 0))
            rs3.metric("LOW", tiers.get("LOW", 0))
            rs4.metric("Total Scored", len(rel_df))
            display_cols = [
                c for c in ["source", "reliability_tier", "reliability_score", "total_published", "corroborated", "contradicted"]
                if c in rel_df.columns
            ]
            st.dataframe(rel_df[display_cols], use_container_width=True)
        else:
            st.info("No reliability data yet - scores accumulate as narratives are corroborated.")
    except Exception as reliability_exc:
        st.info(f"Source reliability data unavailable: {reliability_exc}")

    st.divider()

    st.subheader("Multi-Source Events")
    multi_source_events = dashboard_data.load_multi_source_events(limit=50)
    if multi_source_events:
        st.dataframe(pd.DataFrame(multi_source_events), use_container_width=True)
    else:
        st.info("No canonical events stored yet.")

    st.divider()

    st.subheader("Narrative Memory")
    st.caption("Long-term narrative tracking - recurring themes and framing patterns")
    narrative_memory = dashboard_data.load_narrative_memory()
    if narrative_memory:
        memory_df = pd.DataFrame(narrative_memory)
        display_cols = [
            column
            for column in [
                "narrative_title",
                "narrative_description",
                "first_seen",
                "last_seen",
                "mention_count",
                "recurrence_count",
                "status",
            ]
            if column in memory_df.columns
        ]
        st.dataframe(
            memory_df[display_cols] if display_cols else memory_df,
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No narrative memory records yet.")


def render_actors_and_networks(*, monitoring_snap, selected_narrative=None, selected_posts=None):
    st.subheader("Coordinated Narrative Activity")
    groups = detect_coordination()
    selected_posts = selected_posts or []
    selected_text = " ".join(str(post).lower() for post in selected_posts[:10])
    selected_title = str((selected_narrative or {}).get("narrative_title") or "").lower()
    if not groups:
        st.success("No coordinated activity detected.")
    else:
        coord_df = pd.DataFrame(groups)
        if selected_narrative and not coord_df.empty:
            coord_df = coord_df[
                coord_df.apply(
                    lambda row: any(
                        term and term in str(row.to_dict()).lower()
                        for term in re.split(r"\W+", f"{selected_title} {selected_text}")
                        if len(term) > 4
                    ),
                    axis=1,
                )
            ]
        coord_c1, coord_c2 = st.columns([1, 3])
        with coord_c1:
            st.metric("Coordination Groups", len(coord_df), delta="ALERT" if len(coord_df) else None, delta_color="inverse")
        with coord_c2:
            if not coord_df.empty:
                st.dataframe(coord_df, use_container_width=True)
            else:
                st.info("No coordination groups could be tied confidently to the selected narrative.")
        with st.expander("Group Details", expanded=False):
            for group in coord_df.to_dict(orient="records")[:10]:
                st.warning(
                    f"**Accounts:** {group.get('accounts')}  |  "
                    f"**Posts:** {group.get('posts')}  |  "
                    f"**Start:** {group.get('start_time')}"
                )
        dashboard_common.render_data_status(
            completeness=1.0 if not coord_df.empty else 0.4,
            label="Coordination linkage",
        )

    st.divider()

    st.subheader("Influence Detection")
    try:
        authors, sources_inf = get_influence_scores()
        if authors is not None and sources_inf is not None:
            inf1, inf2 = st.columns(2)
            with inf1:
                st.caption("Top Amplifying Authors")
                st.dataframe(authors, use_container_width=True)
            with inf2:
                st.caption("Top Amplifying Sources")
                st.dataframe(sources_inf, use_container_width=True)
        else:
            st.info("No influence data yet.")
    except Exception as influence_exc:
        st.info(f"Influence data unavailable: {influence_exc}")

    st.divider()

    st.subheader("Actor Registry")
    st.caption("Cross-platform actor identities - persistent, deduplicated, risk-scored")
    try:
        actors_reg = dashboard_data.load_actor_registry(limit=50)
        if actors_reg:
            ar_df = pd.DataFrame(actors_reg)
            if selected_narrative:
                title_terms = [
                    term
                    for term in re.split(r"\W+", f"{selected_title} {selected_text}")
                    if len(term) > 4
                ]
                if title_terms:
                    scoped = ar_df[
                        ar_df.apply(
                            lambda row: any(
                                term in str(row.to_dict()).lower()
                                for term in title_terms
                            ),
                            axis=1,
                        )
                    ]
                    if not scoped.empty:
                        st.caption("Showing actors scoped to the selected narrative when possible.")
                        ar_df = scoped
            ar1, ar2, ar3, ar4 = st.columns(4)
            ar1.metric("Total Actors", len(actors_reg))
            ar2.metric("CRITICAL Risk", sum(1 for actor in actors_reg if actor.get("risk_tier") == "CRITICAL"))
            ar3.metric("HIGH Risk", sum(1 for actor in actors_reg if actor.get("risk_tier") == "HIGH"))
            ar4.metric("CIB-Linked", sum(1 for actor in actors_reg if actor.get("cib_count", 0) > 0))

            ar_col1, ar_col2 = st.columns([2, 1])
            with ar_col1:
                display_cols = [
                    c for c in ["canonical_name", "risk_tier", "risk_score", "narrative_count", "cib_count", "platforms"]
                    if c in ar_df.columns
                ]
                st.dataframe(ar_df[display_cols].head(30), use_container_width=True)
            with ar_col2:
                if "risk_tier" in ar_df.columns:
                    tier_df = ar_df["risk_tier"].value_counts().reset_index()
                    tier_df.columns = ["tier", "count"]
                    st.plotly_chart(
                        px.pie(tier_df, names="tier", values="count", title="Risk Tiers", color="tier", color_discrete_map=dashboard_common.TIER_COLORS),
                        use_container_width=True,
                    )
            dashboard_common.render_data_status(
                completeness=1.0 if not ar_df.empty else 0.3,
                label="Actor linkage",
            )
        else:
            st.info("No actors registered yet.")
    except Exception as actor_exc:
        st.info(f"Actor registry unavailable: {actor_exc}")

    st.divider()

    st.subheader("Ontology Graph")
    st.caption("Persistent typed object graph - actors, narratives, inferred relationships")
    ont_conn, ont_cur = None, None
    try:
        from app.storage.db_provider import connect as ont_connect

        ont_conn = ont_connect()
        ont_cur = ont_conn.cursor()

        stats = get_graph_stats(ont_cur)
        o1, o2, o3, o4 = st.columns(4)
        o1.metric("Actors", stats.get("total_actors", 0))
        o2.metric("Narratives", stats.get("total_narratives", 0))
        o3.metric("Relationships", stats.get("total_relationships", 0))
        rel_types = stats.get("relationships_by_type", {})
        o4.metric("Rel Types", len(rel_types))

        ont_actors = list_actors(ont_cur, limit=50, order_by="risk_score")
        if ont_actors:
            oa_df = pd.DataFrame(ont_actors)
            display_cols = [c for c in ["canonical", "actor_type", "risk_score", "appearance_count", "platforms", "aliases", "first_seen", "last_seen"] if c in oa_df.columns]
            st.dataframe(oa_df[display_cols], use_container_width=True)

            oa1, oa2 = st.columns(2)
            with oa1:
                if "actor_type" in oa_df.columns:
                    atc = oa_df["actor_type"].value_counts().reset_index()
                    atc.columns = ["actor_type", "count"]
                    st.plotly_chart(
                        px.pie(atc, names="actor_type", values="count", title="Actor Type Distribution", color_discrete_sequence=px.colors.qualitative.Set2),
                        use_container_width=True,
                    )
            with oa2:
                if "risk_score" in oa_df.columns:
                    fig_rs = px.histogram(oa_df, x="risk_score", nbins=20, title="Risk Score Distribution", color_discrete_sequence=["#f97316"])
                    fig_rs.add_vline(x=0.7, line_dash="dash", line_color="red", annotation_text="High risk")
                    st.plotly_chart(fig_rs, use_container_width=True)
        else:
            st.info("No actors yet - populated as narratives are processed.")

        if rel_types:
            rel_df = pd.DataFrame([{"rel_type": key, "count": value} for key, value in rel_types.items()]).sort_values("count", ascending=False)
            st.plotly_chart(
                px.bar(rel_df, x="rel_type", y="count", color="rel_type", title="Relationship Types in Ontology", color_discrete_sequence=px.colors.qualitative.Bold),
                use_container_width=True,
            )

        graph_data = export_full_graph(ont_cur, limit_nodes=150)
        nodes = graph_data.get("nodes", [])
        edges = graph_data.get("edges", [])
        if nodes and edges:
            graph = nx.Graph()
            for node in nodes:
                graph.add_node(node["id"], **node)
            for edge in edges:
                graph.add_edge(edge["from_id"], edge["to_id"], weight=edge.get("strength", 0.5), rel_type=edge.get("rel_type", ""))
            ont_pos = nx.spring_layout(graph, seed=42, k=0.8)
            rel_colors_map = {
                "AMPLIFIES": "#94a3b8",
                "CO_OCCURS": "#f97316",
                "COORDINATES": "#dc2626",
                "ORIGINATES": "#7c3aed",
                "BELONGS_TO": "#0ea5e9",
                "TARGETS": "#16a34a",
            }
            edge_traces = []
            for edge in edges:
                if edge["from_id"] in ont_pos and edge["to_id"] in ont_pos:
                    x0, y0 = ont_pos[edge["from_id"]]
                    x1, y1 = ont_pos[edge["to_id"]]
                    edge_traces.append(
                        go.Scatter(
                            x=[x0, x1, None],
                            y=[y0, y1, None],
                            mode="lines",
                            line=dict(width=max(0.5, edge.get("strength", 0.3) * 3), color=rel_colors_map.get(edge.get("rel_type", ""), "#94a3b8")),
                            hoverinfo="none",
                            showlegend=False,
                        )
                    )
            nnx, nny, nnt, nnc, nns = [], [], [], [], []
            for node in nodes:
                if node["id"] not in ont_pos:
                    continue
                x, y = ont_pos[node["id"]]
                nnx.append(x)
                nny.append(y)
                nnt.append(node.get("label", node["id"][:8]))
                object_type = node.get("object_type", "ACTOR")
                nnc.append("#dc2626" if object_type == "ACTOR" else "#0ea5e9")
                risk = node.get("risk_score") or (node.get("nti_score", 0) / 100)
                nns.append(max(6, int(6 + risk * 20)))
            node_trace = go.Scatter(
                x=nnx,
                y=nny,
                mode="markers+text",
                hoverinfo="text",
                text=nnt,
                textposition="top center",
                textfont=dict(size=8),
                marker=dict(size=nns, color=nnc, line=dict(width=1, color="white")),
            )
            fig_net = go.Figure(
                data=edge_traces + [node_trace],
                layout=go.Layout(
                    title="Ontology Network (red=Actor, blue=Narrative)",
                    showlegend=False,
                    hovermode="closest",
                    margin=dict(b=20, l=5, r=5, t=40),
                    xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                    yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                    height=500,
                    paper_bgcolor="#0e1117",
                    plot_bgcolor="#0e1117",
                    font=dict(color="white"),
                ),
            )
            st.plotly_chart(fig_net, use_container_width=True)
        elif nodes:
            st.info(f"{len(nodes)} nodes - edges appear once narratives are linked to actors.")
        else:
            st.info("Ontology graph is empty - run the pipeline.")
    except Exception as ontology_exc:
        st.info(f"Ontology data unavailable: {ontology_exc}")
    finally:
        try:
            if ont_cur:
                ont_cur.close()
        except Exception:
            pass

    st.divider()

    st.subheader("Coordinated Inauthentic Behavior (CIB)")
    try:
        cib_events = get_cib_flagged_events(limit=20, min_score=0.3)
        cib_summary = monitoring_snap.get("cib", {})
        c1, c2 = st.columns(2)
        c1.metric("Flagged Events", cib_summary.get("flagged_events", 0))
        c2.metric("Avg CIB Score", f"{cib_summary.get('avg_cib_score', 0.0):.3f}")
        if cib_events:
            cib_df = pd.DataFrame(cib_events)
            display_cols = [c for c in ["event_id", "platform", "source", "title", "cib_score", "created_at"] if c in cib_df.columns]
            st.dataframe(cib_df[display_cols], use_container_width=True)
        else:
            st.success("No coordinated behavior detected above threshold.")
    except Exception as cib_exc:
        st.info(f"CIB data unavailable: {cib_exc}")

    st.divider()

    st.subheader("Entity Intelligence")
    try:
        top_entities = get_top_entities(limit=20, offset=0)
        top_entities_df = pd.DataFrame(top_entities or [])
        if not top_entities_df.empty:
            ei1, ei2 = st.columns([2, 1])
            with ei1:
                st.dataframe(top_entities_df, use_container_width=True)
            with ei2:
                if "entity_type" in top_entities_df.columns:
                    etc = top_entities_df["entity_type"].value_counts().reset_index()
                    etc.columns = ["type", "count"]
                    st.plotly_chart(px.bar(etc, x="type", y="count", title="Entity Types"), use_container_width=True)
        else:
            st.info("No entity data yet - extracted during ingestion.")
    except Exception as entity_exc:
        st.info(f"Entity data unavailable: {entity_exc}")


def render_timeline_propagation_campaigns(*, stored_narratives, selected_narrative, activity_df):
    st.subheader("Narrative Timeline")
    st.caption("Selected narrative timeline, activity velocity, propagation, mutation, lifecycle, and campaign context.")
    selected_posts = []
    if selected_narrative:
        try:
            selected_posts = json.loads(selected_narrative.get("posts_json") or "[]")
        except Exception:
            selected_posts = []
    try:
        timeline_df = get_narrative_timeline()
        if timeline_df is not None and not timeline_df.empty:
            scoped_timeline = timeline_df.copy()
            x_column = "created_at" if "created_at" in scoped_timeline.columns else "date"
            y_column = "posts" if "posts" in scoped_timeline.columns else "count"
            if selected_narrative and activity_df is not None and not activity_df.empty and selected_posts:
                matched_rows = []
                for post in selected_posts[:20]:
                    post_short = str(post)[:120]
                    for _, row in activity_df.iterrows():
                        title = str(row.get("title", "") or "")
                        content = str(row.get("content", "") or "")
                        if post_short and (post_short in content or post_short in title):
                            matched_rows.append(dict(row))
                            break
                if matched_rows:
                    matched_df = pd.DataFrame(matched_rows)
                    if "created_at" in matched_df.columns:
                        matched_df["created_at"] = pd.to_datetime(matched_df["created_at"], errors="coerce", utc=True)
                        matched_df = matched_df.dropna(subset=["created_at"])
                        if not matched_df.empty:
                            scoped_timeline = (
                                matched_df.set_index("created_at")
                                .resample("10min")
                                .size()
                                .reset_index(name="posts")
                            )
                            x_column = "created_at"
                            y_column = "posts"
            else:
                scoped_timeline = timeline_df
            st.plotly_chart(
                px.line(
                    scoped_timeline,
                    x=x_column,
                    y=y_column,
                    title="Narrative Timeline",
                    markers=True,
                ),
                use_container_width=True,
            )
            dashboard_common.render_data_status(
                completeness=1.0 if not scoped_timeline.empty else 0.4,
                label="Timeline coverage",
            )
        else:
            st.info("No timeline data yet.")
    except Exception as timeline_exc:
        st.info(f"Timeline unavailable: {timeline_exc}")

    try:
        velocity_value = detect_velocity(int(selected_narrative.get("id"))) if selected_narrative else detect_velocity()
        velocity_value = float(velocity_value)
        v1, v2 = st.columns([1, 3])
        with v1:
            v1.metric("Velocity", f"{velocity_value:.2f}x")
        with v2:
            velocity_df = pd.DataFrame(
                [{"scope": "Selected Narrative" if selected_narrative else "Global", "velocity_score": velocity_value}]
            )
            st.plotly_chart(
                px.bar(
                    velocity_df,
                    x="scope",
                    y="velocity_score",
                    color="velocity_score",
                    title="Narrative Velocity",
                    color_continuous_scale="Reds",
                ),
                use_container_width=True,
            )
    except Exception as velocity_exc:
        st.info(f"Velocity unavailable: {velocity_exc}")

    st.divider()
    st.subheader("Narrative Spread Graph")
    spread_graph = nx.Graph()
    if selected_narrative and activity_df is not None and not activity_df.empty:
        narrative_node = f"Narrative {selected_narrative.get('id')}: {(selected_narrative.get('narrative_title') or '')[:35]}".strip(": ")
        spread_graph.add_node(narrative_node)
        matched_rows = []
        for post in selected_posts[:10]:
            post_short = str(post)[:120]
            for _, row in activity_df.iterrows():
                title = str(row.get("title", "") or "")
                content = str(row.get("content", "") or "")
                if post_short and (post_short in content or post_short in title):
                    matched_rows.append(dict(row))
                    break
        for row in matched_rows:
            platform_src = row.get("platform") or row.get("source") or "Unknown"
            spread_graph.add_node(platform_src)
            spread_graph.add_edge(platform_src, narrative_node)
    else:
        platform_lookup = {}
        if activity_df is not None and not activity_df.empty and "platform" in activity_df.columns and "content" in activity_df.columns:
            for _, row in activity_df.iterrows():
                platform_lookup[str(row.get("content", ""))[:60]] = row.get("platform", "Unknown")

        for narrative in stored_narratives or []:
            narrative_id = narrative.get("id", 0)
            narrative_node = (f"Narrative {narrative_id}: " + (narrative.get("narrative_title") or "")[:35]).strip(": ")
            spread_graph.add_node(narrative_node)
            try:
                posts = json.loads(narrative.get("posts_json") or "[]")
            except Exception:
                posts = []
            for post in posts[:5]:
                platform_src = platform_lookup.get(str(post)[:60], "Unknown")
                spread_graph.add_node(platform_src)
                spread_graph.add_edge(platform_src, narrative_node)

    if spread_graph.number_of_nodes() == 0:
        st.info("No spread graph data yet - run the pipeline to collect events.")
    else:
        pos_spread = nx.spring_layout(spread_graph, seed=42)
        node_x, node_y, node_labels, node_colors = [], [], [], []
        for node in spread_graph.nodes():
            x_pos, y_pos = pos_spread[node]
            node_x.append(x_pos)
            node_y.append(y_pos)
            node_labels.append(node)
            node_colors.append("#EF553B" if str(node).startswith("Narrative") else "#636EFA")
        fig_spread = px.scatter(x=node_x, y=node_y, text=node_labels, title="Narrative-Source Spread Network")
        fig_spread.update_traces(textposition="top center", marker=dict(size=20, color=node_colors))
        fig_spread.update_layout(
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        )
        st.plotly_chart(fig_spread, use_container_width=True)
        dashboard_common.render_data_status(
            completeness=1.0 if spread_graph.number_of_nodes() > 1 else 0.3,
            label="Spread graph completeness",
        )

    st.divider()
    st.subheader("Narrative Propagation Network")
    propagation_df = get_propagation_data()
    if selected_narrative and activity_df is not None and not activity_df.empty and selected_posts:
        matched_rows = []
        for post in selected_posts[:10]:
            post_short = str(post)[:120]
            for _, row in activity_df.iterrows():
                title = str(row.get("title", "") or "")
                content = str(row.get("content", "") or "")
                if post_short and (post_short in content or post_short in title):
                    matched_rows.append(dict(row))
                    break
        if matched_rows:
            matched_df = pd.DataFrame(matched_rows)
            if "created_at" in matched_df.columns and "source" in matched_df.columns:
                matched_df["created_at"] = pd.to_datetime(matched_df["created_at"], errors="coerce", utc=True)
                matched_df = matched_df.dropna(subset=["created_at", "source"]).sort_values("created_at")
                propagation_rows = []
                for index in range(len(matched_df) - 1):
                    row_a = matched_df.iloc[index]
                    row_b = matched_df.iloc[index + 1]
                    if row_a["source"] != row_b["source"]:
                        propagation_rows.append({"from": row_a["source"], "to": row_b["source"]})
                if propagation_rows:
                    propagation_df = pd.DataFrame(propagation_rows)
    if propagation_df is None or propagation_df.empty:
        st.info("No propagation data yet.")
    else:
        propagation_graph = nx.DiGraph()
        for _, row in propagation_df.iterrows():
            propagation_graph.add_edge(row["from"], row["to"])
        pos_prop = nx.spring_layout(propagation_graph)
        prop_x, prop_y, prop_labels = [], [], []
        for node in propagation_graph.nodes():
            x_pos, y_pos = pos_prop[node]
            prop_x.append(x_pos)
            prop_y.append(y_pos)
            prop_labels.append(node)
        fig_prop = px.scatter(x=prop_x, y=prop_y, text=prop_labels, title="Propagation Network")
        fig_prop.update_traces(textposition="top center", marker=dict(size=20))
        fig_prop.update_layout(
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        )
        st.plotly_chart(fig_prop, use_container_width=True)
        dashboard_common.render_data_status(
            completeness=1.0 if propagation_graph.number_of_nodes() > 1 else 0.3,
            label="Propagation coverage",
        )

    st.divider()
    st.subheader("Narrative Mutations - Framing-Shift Detection")
    st.caption(
        "Detects when a narrative changes framing mid-spread. "
        "Flagged when consecutive 24-hour embedding centroids diverge beyond threshold."
    )
    try:
        mutation_options = {
            f"[{row.get('risk_level', '?')}] {(row.get('narrative_title') or '')[:60]} (ID {row.get('id')})": row.get("id")
            for row in (stored_narratives[:30] if stored_narratives else [])
        }
        if mutation_options:
            default_index = 0
            if selected_narrative:
                mutation_values = list(mutation_options.values())
                try:
                    default_index = next(
                        index
                        for index, value in enumerate(mutation_values)
                        if str(value) == str(selected_narrative.get("id"))
                    )
                except StopIteration:
                    default_index = 0
            mut_sel_col, mut_ctrl_col = st.columns([2, 2])
            with mut_sel_col:
                mutation_label = st.selectbox(
                    "Select narrative",
                    list(mutation_options.keys()),
                    index=default_index,
                    key="mut_narrative_sel",
                )
                mutation_narrative_id = mutation_options[mutation_label]
            with mut_ctrl_col:
                mutation_lookback = st.slider("Lookback (hours)", 24, 336, 168, 24, key="mut_lookback")
                mutation_threshold = st.slider("Threshold", 0.1, 0.9, 0.35, 0.05, key="mut_threshold")

            if st.button("Run Mutation Detection", key="run_mutation_btn", type="primary"):
                with st.spinner("Analysing framing shifts..."):
                    try:
                        from app.intelligence.narrative_mutation import detect_mutations

                        mutations = detect_mutations(
                            mutation_narrative_id,
                            lookback_hours=mutation_lookback,
                            threshold=mutation_threshold,
                        )
                        if mutations:
                            st.warning(f"{len(mutations)} framing mutation(s) detected")
                            for mutation in mutations:
                                with st.expander(
                                    f"Mutation at {str(mutation.detected_at)[:16]} - cosine delta: {mutation.similarity_score:.3f}",
                                    expanded=True,
                                ):
                                    mc1, mc2 = st.columns(2)
                                    mc1.markdown(f"**Original framing:**\n\n> {mutation.original_framing}")
                                    mc2.markdown(f"**New framing:**\n\n> {mutation.new_framing}")
                                    st.caption(
                                        f"Events before: {mutation.event_count_before} | "
                                        f"After: {mutation.event_count_after} | "
                                        f"Bucket: {str(mutation.bucket_start)[:10]} to {str(mutation.bucket_end)[:10]}"
                                    )
                        else:
                            st.success("No significant framing mutations detected in this window.")
                    except Exception as mutation_run_exc:
                        st.error(f"Mutation detection failed: {mutation_run_exc}")

            try:
                from app.intelligence.narrative_mutation import get_narrative_mutations

                stored_mutations = get_narrative_mutations(mutation_narrative_id)
                if stored_mutations:
                    st.subheader(f"Stored Mutations ({len(stored_mutations)})")
                    mutation_df = pd.DataFrame(stored_mutations)
                    for column in ("detected_at", "bucket_start", "bucket_end"):
                        if column in mutation_df.columns:
                            mutation_df[column] = mutation_df[column].astype(str).str[:19]
                    st.dataframe(mutation_df, use_container_width=True)
                    summary_rows = []
                    for mutation in stored_mutations[:5]:
                        summary_rows.append(
                            {
                                "Detected": str(mutation.get("detected_at") or "")[:19],
                                "What changed": (
                                    f"{str(mutation.get('original_framing') or '')[:80]} -> "
                                    f"{str(mutation.get('new_framing') or '')[:80]}"
                                ),
                            }
                        )
                    if summary_rows:
                        st.markdown("**What changed**")
                        st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)
                    dashboard_common.render_data_status(
                        completeness=1.0 if stored_mutations else 0.3,
                        label="Mutation evidence",
                    )
            except Exception:
                pass
        else:
            st.info("No narratives in database - run the pipeline.")
    except Exception as mutation_exc:
        st.info(f"Mutation detection unavailable: {mutation_exc}")

    st.divider()
    st.subheader("Narrative Lifecycle")
    st.caption("State machine: EMERGING > GROWING > PEAK > DECLINING > DORMANT")
    try:
        lifecycle_distribution = dashboard_data.load_lifecycle_distribution()
        lifecycle_states = ["EMERGING", "GROWING", "PEAK", "DECLINING", "DORMANT"]
        if lifecycle_distribution:
            lifecycle_cols = st.columns(5)
            for column, state in zip(lifecycle_cols, lifecycle_states):
                column.metric(state, lifecycle_distribution.get(state, 0))
            lifecycle_df = pd.DataFrame(
                [{"state": state, "count": lifecycle_distribution.get(state, 0)} for state in lifecycle_states]
            )
            st.plotly_chart(
                px.bar(
                    lifecycle_df,
                    x="state",
                    y="count",
                    color="state",
                    title="Narratives by Lifecycle State",
                    color_discrete_map={
                        "EMERGING": "#6366f1",
                        "GROWING": "#f97316",
                        "PEAK": "#dc2626",
                        "DECLINING": "#eab308",
                        "DORMANT": "#6b7280",
                    },
                ),
                use_container_width=True,
            )
        else:
            st.info("No lifecycle data yet.")

        if stored_narratives:
            lifecycle_options = {
                f"{row.get('narrative_title', 'Narrative ' + str(row.get('id')))} [{row.get('risk_level', 'LOW')}]": row.get("id")
                for row in stored_narratives[:20]
            }
            lifecycle_default_index = 0
            if selected_narrative:
                lifecycle_values = list(lifecycle_options.values())
                try:
                    lifecycle_default_index = next(
                        index
                        for index, value in enumerate(lifecycle_values)
                        if str(value) == str(selected_narrative.get("id"))
                    )
                except StopIteration:
                    lifecycle_default_index = 0
            lifecycle_selection = st.selectbox(
                "Lifecycle history for narrative:",
                list(lifecycle_options.keys()),
                index=lifecycle_default_index,
                key="lc_select",
            )
            if lifecycle_selection:
                lifecycle_narrative_id = lifecycle_options[lifecycle_selection]
                try:
                    from app.intelligence.narrative_lifecycle import get_lifecycle_history

                    lifecycle_history = get_lifecycle_history(lifecycle_narrative_id)
                    if lifecycle_history:
                        st.dataframe(pd.DataFrame(lifecycle_history), use_container_width=True)
                    else:
                        st.info("No lifecycle transitions recorded yet.")
                except Exception as lifecycle_history_exc:
                    st.info(f"Lifecycle history unavailable: {lifecycle_history_exc}")
    except Exception as lifecycle_exc:
        st.info(f"Lifecycle data unavailable: {lifecycle_exc}")

    st.divider()
    st.subheader("Campaign Attribution")
    st.caption("Recurring narrative campaigns - actor fingerprinting, recurrence detection, next-peak prediction")
    try:
        campaign_summary = get_campaign_threat_summary()
        campaigns = campaign_summary.get("campaigns", [])
        if selected_narrative and campaigns:
            selected_terms = [
                term
                for term in re.split(
                    r"\W+",
                    f"{selected_narrative.get('narrative_title', '')} {selected_narrative.get('narrative_description', '')}".lower(),
                )
                if len(term) > 4
            ]
            scoped_campaigns = [
                campaign
                for campaign in campaigns
                if any(term in str(campaign).lower() for term in selected_terms)
            ]
            if scoped_campaigns:
                campaigns = scoped_campaigns
        if campaigns:
            cam1, cam2, cam3, cam4 = st.columns(4)
            cam1.metric("Active Campaigns", campaign_summary.get("active_campaigns", 0))
            cam2.metric("CRITICAL", sum(1 for campaign in campaigns if campaign.get("risk_tier") == "CRITICAL"))
            cam3.metric("HIGH", sum(1 for campaign in campaigns if campaign.get("risk_tier") == "HIGH"))
            cam4.metric("With Prediction", sum(1 for campaign in campaigns if campaign.get("predicted_next_peak")))

            campaign_df = pd.DataFrame(campaigns)
            display_cols = [
                column
                for column in ["campaign_id", "title", "status", "risk_tier", "risk_score", "narrative_count", "attribution", "predicted_next_peak"]
                if column in campaign_df.columns
            ]
            st.dataframe(campaign_df[display_cols], use_container_width=True)

            if "risk_score" in campaign_df.columns:
                st.plotly_chart(
                    px.bar(
                        campaign_df.sort_values("risk_score", ascending=False).head(10),
                        x="campaign_id",
                        y="risk_score",
                        color="risk_tier",
                        title="Campaign Risk Scores",
                        color_discrete_map=dashboard_common.TIER_COLORS,
                    ),
                    use_container_width=True,
                )

            top_campaign = campaigns[0]
            with st.expander("Top Campaign Details", expanded=True):
                st.info(top_campaign.get("attribution", "No attribution available"))
                d1, d2 = st.columns(2)
                with d1:
                    if top_campaign.get("top_actors"):
                        st.write("**Top Actors:**", ", ".join(top_campaign["top_actors"]))
                    if top_campaign.get("platforms"):
                        st.write("**Platforms:**", ", ".join(top_campaign["platforms"]))
                with d2:
                    if top_campaign.get("run_intervals_hours"):
                        intervals = top_campaign["run_intervals_hours"]
                        st.write(f"**Recurrence (hrs):** {', '.join(str(round(hours, 1)) for hours in intervals[-5:])}")
                    if top_campaign.get("predicted_next_peak"):
                        st.write(f"**Next peak:** {top_campaign['predicted_next_peak']}")
            dashboard_common.render_data_status(
                completeness=1.0 if campaigns else 0.3,
                label="Campaign linkage",
            )
        else:
            st.info("No active campaigns - emerge after 2+ matching narratives over time.")
    except Exception as campaign_exc:
        st.info(f"Campaign data unavailable: {campaign_exc}")
