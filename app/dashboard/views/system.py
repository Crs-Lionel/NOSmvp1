from __future__ import annotations

import pandas as pd
import streamlit as st


def render_environment_details(*, settings):
    with st.expander("Environment Details", expanded=False):
        st.caption(
            f"Env: {settings.app_env} | DB: {settings.database_backend} | "
            f"Queue: {settings.queue_backend}"
        )
        st.caption(f"Host: {settings.dashboard_host} | User: {settings.dashboard_username}")
        view_counts = st.session_state.get("workflow_view_counts", {})
        if view_counts:
            st.caption("Workflow View Visits (current session)")
            st.dataframe(
                pd.DataFrame([{"view": key, "visits": value} for key, value in view_counts.items()]),
                use_container_width=True,
                hide_index=True,
            )


def render_system_metrics(*, metrics, run_summary, table_exists_fn):
    st.subheader("System Metrics")
    missing_support_tables = []
    if not table_exists_fn("collector_run_history"):
        missing_support_tables.append("collector_run_history")
    if missing_support_tables:
        st.warning(
            "System console is in degraded mode for some panels. Missing support tables: "
            + ", ".join(missing_support_tables)
        )

    sm1, sm2, sm3, sm4 = st.columns(4)
    sm1.metric("Activity Rows", metrics.get("activity_rows", 0))
    sm2.metric("Event Rows", metrics.get("event_rows", 0))
    sm3.metric("Classified Rows", metrics.get("classified_rows", 0))
    sm4.metric("Sources", metrics.get("sources", 0))

    sm5, sm6 = st.columns(2)
    sm5.metric("Collector Runs (24h)", run_summary.get("total_runs", 0))
    sm6.metric("Collector Failures (24h)", run_summary.get("failed_runs", 0))


def render_worker_state(*, monitoring_snap, metrics, worker_state_df):
    st.subheader("Worker State")
    ws1, ws2, ws3 = st.columns(3)
    ws1.metric("Healthy Workers", monitoring_snap.get("workers", {}).get("healthy_workers", 0))
    ws2.metric("Degraded Workers", monitoring_snap.get("workers", {}).get("degraded_workers", 0))
    ws3.metric("Active Leases", monitoring_snap.get("workers", {}).get("active_leases", 0))

    if not worker_state_df.empty:
        st.dataframe(worker_state_df, use_container_width=True)
    else:
        st.info("No worker heartbeat state recorded yet.")

    lease_rows = [
        {"worker_name": worker_name, "ttl_seconds": lease_state.get("ttl_seconds")}
        for worker_name, lease_state in metrics.get("worker_leases", {}).items()
    ]
    if lease_rows:
        st.caption("Active Worker Leases")
        st.dataframe(pd.DataFrame(lease_rows), use_container_width=True)


def render_collector_run_history(*, recent_failures_df, recent_runs_df):
    st.subheader("Collector Run History")
    if not recent_failures_df.empty:
        st.caption("Recent Failures")
        st.dataframe(recent_failures_df, use_container_width=True)
    else:
        st.success("No recent collector failures.")

    if not recent_runs_df.empty:
        st.caption("Recent Runs")
        st.dataframe(recent_runs_df, use_container_width=True)


def render_collector_chain_health():
    st.subheader("Collector Chain Health")
    try:
        from app.pipeline.ingestion_pipeline import chain_status

        chain_rows = chain_status()
        if chain_rows:
            chain_data = []
            for row in chain_rows:
                state = row.get("circuit_state", "CLOSED")
                state_display = {
                    "CLOSED": "HEALTHY",
                    "OPEN": "OPEN (recovering)",
                    "HALF_OPEN": "HALF-OPEN (testing)",
                }.get(state, state)
                chain_data.append(
                    {
                        "Collector": row.get("name", "?"),
                        "Tier": row.get("tier", "?"),
                        "Source ID": row.get("source_id", "?"),
                        "Available": "Yes" if row.get("available") else "No",
                        "State": state_display,
                        "Failures": row.get("failure_count", 0),
                        "Last Success": row.get("last_success", "Never") or "Never",
                    }
                )
            chain_df = pd.DataFrame(chain_data)
            st.dataframe(chain_df, use_container_width=True)
        else:
            st.info("No chain status available - chains load on first ingestion run.")
    except Exception as chain_exc:
        st.caption(f"Chain status unavailable: {chain_exc}")


def render_source_volume_breakdown(*, source_breakdown_df):
    if not source_breakdown_df.empty:
        st.caption("Source Volume Breakdown")
        st.dataframe(source_breakdown_df, use_container_width=True)


def render_capability_scorecards(*, runtime_capabilities):
    st.subheader("Capability Readiness")
    summary = runtime_capabilities.get("catalog_summary", {})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Catalog Sources", summary.get("total_sources", 0))
    c2.metric("Ready Sources", summary.get("ready_sources", 0))
    c3.metric("Credential Blocked", summary.get("credential_blocked_sources", 0))
    c4.metric("Ready Channels", summary.get("deployment_channels_ready", 0))

    sources = runtime_capabilities.get("collectors", [])
    if sources:
        source_rows = []
        for source in sources:
            scorecard = source.get("scorecard", {})
            source_rows.append(
                {
                    "Source": source.get("display_name"),
                    "State": source.get("operational_state"),
                    "Readiness": source.get("readiness"),
                    "Maturity": source.get("maturity"),
                    "Reliability": scorecard.get("reliability_tier") or "UNKNOWN",
                    "Success Rate": scorecard.get("success_rate"),
                    "Runs (24h)": scorecard.get("total_runs", 0),
                    "Freshness SLA (m)": source.get("freshness_sla_minutes"),
                }
            )
        st.caption("Source Readiness Scorecards")
        st.dataframe(pd.DataFrame(source_rows), use_container_width=True, hide_index=True)

    channels = runtime_capabilities.get("deployment_channels", [])
    if channels:
        channel_rows = []
        for channel in channels:
            validation = channel.get("validation", {})
            channel_rows.append(
                {
                    "Channel": channel.get("channel_name"),
                    "Readiness": channel.get("readiness"),
                    "Validation": validation.get("validation_status"),
                    "Missing Env Vars": ", ".join(validation.get("missing_env_vars", [])) or "-",
                    "Governance": channel.get("governance_tier"),
                    "Rate Limit RPM": channel.get("rate_limit_rpm", 0),
                }
            )
        st.caption("Deployment Channel Validation")
        st.dataframe(pd.DataFrame(channel_rows), use_container_width=True, hide_index=True)


def render_trust_scorecards(*, trust_scorecards):
    st.subheader("Workflow Trust Scorecards")
    summary = trust_scorecards.get("summary", {})
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("Workflows", summary.get("workflow_count", 0))
    t2.metric("Healthy", summary.get("healthy", 0))
    t3.metric("Degraded", summary.get("degraded", 0))
    t4.metric("Blocked", summary.get("blocked", 0))

    rows = []
    for card in trust_scorecards.get("scorecards", []):
        rows.append(
            {
                "Workflow": card.get("title"),
                "Status": card.get("status"),
                "Trust Score": card.get("trust_score"),
                "Highlights": " | ".join(card.get("highlights", [])[:3]),
            }
        )
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
