import json
from datetime import datetime, timedelta, timezone

from app.config.settings import get_settings
from app.services.alerting import get_alert_summary
from app.services.auth import get_masked_runtime_profile
from app.services.http_client import post
from app.services.llm_service import get_usage_summary
from app.services.logger import get_logger
from app.services.runtime_capabilities import get_runtime_capabilities
from app.services.tenant_context import tenant_clause
from app.storage.audit_repository import get_audit_summary
from app.storage.metrics_repository import get_system_metrics
from app.storage.run_history_repository import get_run_summary
from app.storage.worker_state_repository import get_worker_state_summary


def _get_cib_summary() -> dict:
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute
        conn = connect()
        try:
            t_clause, t_params = tenant_clause()
            row = execute(
                conn,
                f"SELECT COUNT(*) AS cnt FROM narrative_events WHERE cib_flag = 1 AND {t_clause}",
                t_params,
            ).fetchone()
            flagged = int(dict(row)["cnt"]) if row else 0
            row2 = execute(
                conn,
                f"SELECT AVG(cib_score) AS avg FROM narrative_events WHERE cib_score IS NOT NULL AND {t_clause}",
                t_params,
            ).fetchone()
            avg_score = round(float(dict(row2)["avg"] or 0), 4) if row2 else 0.0
        finally:
            return_connection(conn)
        return {"flagged_events": flagged, "avg_cib_score": avg_score}
    except Exception:
        return {"flagged_events": 0, "avg_cib_score": 0.0}


def _get_nti_summary() -> dict:
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute
        conn = connect()
        try:
            t_clause, t_params = tenant_clause()
            rows = execute(
                conn,
                f"""
                SELECT tier, COUNT(*) AS cnt, AVG(nti_score) AS avg_score
                FROM nti_scores
                WHERE {t_clause}
                GROUP BY tier
                """,
                t_params,
            ).fetchall()
            tiers = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
            avg_by_tier = {}
            for r in (rows or []):
                d = dict(r)
                tiers[d["tier"]] = int(d["cnt"])
                avg_by_tier[d["tier"]] = round(float(d["avg_score"] or 0), 2)
            total = sum(tiers.values())
            row2 = execute(conn, f"SELECT AVG(nti_score) AS avg FROM nti_scores WHERE {t_clause}", t_params).fetchone()
            avg_nti = round(float(dict(row2)["avg"] or 0), 2) if row2 and dict(row2)["avg"] else 0.0
        finally:
            return_connection(conn)
        return {"total_scored": total, "tiers": tiers, "avg_nti": avg_nti, "avg_by_tier": avg_by_tier}
    except Exception:
        return {"total_scored": 0, "tiers": {}, "avg_nti": 0.0, "avg_by_tier": {}}


def _get_campaign_summary() -> dict:
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute
        conn = connect()
        try:
            t_clause, t_params = tenant_clause()
            rows = execute(
                conn,
                f"SELECT status, COUNT(*) AS cnt FROM campaign_profiles WHERE {t_clause} GROUP BY status",
                t_params,
            ).fetchall()
            statuses = {"ACTIVE": 0, "EMERGING": 0, "DECLINING": 0, "DORMANT": 0}
            for r in (rows or []):
                d = dict(r)
                statuses[d["status"]] = int(d["cnt"])
            crit = execute(
                conn,
                f"SELECT COUNT(*) AS cnt FROM campaign_profiles WHERE risk_tier = 'CRITICAL' AND {t_clause}",
                t_params,
            ).fetchone()
        finally:
            return_connection(conn)
        return {
            "total": sum(statuses.values()),
            "statuses": statuses,
            "critical": int(dict(crit)["cnt"]) if crit else 0,
        }
    except Exception:
        return {"total": 0, "statuses": {}, "critical": 0}


def _get_reliability_summary() -> dict:
    try:
        from app.services.source_reliability import get_all_reliability
        all_rel = get_all_reliability(limit=100)
        tiers = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}
        for r in all_rel:
            tiers[r.get("reliability_tier", "UNKNOWN")] = tiers.get(r.get("reliability_tier", "UNKNOWN"), 0) + 1
        return {"total_sources_scored": len(all_rel), "tiers": tiers}
    except Exception:
        return {"total_sources_scored": 0, "tiers": {}}


def _get_embedding_runtime_summary() -> dict:
    try:
        from app.services.embedding_service import semantic_embeddings_active

        semantic_active = bool(semantic_embeddings_active())
        return {
            "semantic_active": semantic_active,
            "cib_detection_active": semantic_active,
        }
    except Exception:
        return {
            "semantic_active": False,
            "cib_detection_active": False,
        }


def _get_classifier_drift_summary() -> dict:
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        conn = connect()
        try:
            placeholder = "%s" if is_postgres() else "?"
            t_clause, t_params = tenant_clause(placeholder=placeholder)
            compact = "REPLACE(LOWER(analysis), ' ', '')"
            cutoff_iso = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
            total_row = execute(
                conn,
                f"""
                SELECT COUNT(*) AS cnt
                FROM activity_stream
                WHERE analysis IS NOT NULL
                  AND analysis != ''
                  AND created_at >= {placeholder}
                  AND {t_clause}
                """,
                (cutoff_iso, *t_params),
            ).fetchone()
            total = int(dict(total_row)["cnt"]) if total_row else 0
            if total == 0:
                return {"total_classified_24h": 0, "pct_neutral": 0.0, "pct_low_risk": 0.0}

            neutral_row = execute(
                conn,
                f"""
                SELECT COUNT(*) AS cnt
                FROM activity_stream
                WHERE analysis IS NOT NULL
                  AND analysis != ''
                  AND created_at >= {placeholder}
                  AND {compact} LIKE '%"sentiment":"neutral"%'
                  AND {t_clause}
                """,
                (cutoff_iso, *t_params),
            ).fetchone()
            low_row = execute(
                conn,
                f"""
                SELECT COUNT(*) AS cnt
                FROM activity_stream
                WHERE analysis IS NOT NULL
                  AND analysis != ''
                  AND created_at >= {placeholder}
                  AND {compact} LIKE '%"risk_score":"low"%'
                  AND {t_clause}
                """,
                (cutoff_iso, *t_params),
            ).fetchone()
        finally:
            return_connection(conn)
        neutral = int(dict(neutral_row)["cnt"]) if neutral_row else 0
        low = int(dict(low_row)["cnt"]) if low_row else 0
        return {
            "total_classified_24h": total,
            "pct_neutral": round(neutral / total, 4),
            "pct_low_risk": round(low / total, 4),
        }
    except Exception:
        return {"total_classified_24h": 0, "pct_neutral": 0.0, "pct_low_risk": 0.0}


logger = get_logger("monitoring")


def build_monitoring_snapshot() -> dict:
    settings = get_settings()
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runtime_profile": get_masked_runtime_profile(),
        "metrics": get_system_metrics(),
        "collector_runs": get_run_summary(hours=24),
        "audit": get_audit_summary(hours=24),
        "workers": get_worker_state_summary(),
        "alerts": get_alert_summary()["alerts"],
        "monitoring_output_path": str(settings.monitoring_output_path),
        "alert_output_path": str(settings.alert_output_path),
        "cib": _get_cib_summary(),
        "source_reliability": _get_reliability_summary(),
        "nti": _get_nti_summary(),
        "campaigns": _get_campaign_summary(),
        "embedding_runtime": _get_embedding_runtime_summary(),
        "llm_usage": get_usage_summary(),
        "classifier_drift": _get_classifier_drift_summary(),
        "capabilities": get_runtime_capabilities(),
    }


def render_prometheus_metrics(snapshot: dict | None = None) -> str:
    snapshot = snapshot or build_monitoring_snapshot()
    metrics = snapshot["metrics"]
    runs = snapshot["collector_runs"]
    audit = snapshot["audit"]
    workers = snapshot["workers"]
    runtime = snapshot["runtime_profile"]
    embedding_runtime = snapshot.get("embedding_runtime", {})
    llm_usage = snapshot.get("llm_usage", {})
    classifier_drift = snapshot.get("classifier_drift", {})
    lines = [
        "# HELP narrative_activity_rows Total rows in the unified activity stream",
        "# TYPE narrative_activity_rows gauge",
        f"narrative_activity_rows {metrics['activity_rows']}",
        "# HELP narrative_event_rows Total rows in canonical narrative_events storage",
        "# TYPE narrative_event_rows gauge",
        f"narrative_event_rows {metrics['event_rows']}",
        "# HELP narrative_unclassified_rows Total rows pending classification",
        "# TYPE narrative_unclassified_rows gauge",
        f"narrative_unclassified_rows {metrics['unclassified_rows']}",
        "# HELP narrative_sources Distinct active sources in the activity stream",
        "# TYPE narrative_sources gauge",
        f"narrative_sources {metrics['sources']}",
        "# HELP narrative_dead_letter_rows Total rows in the dead-letter store",
        "# TYPE narrative_dead_letter_rows gauge",
        f"narrative_dead_letter_rows {metrics['dead_letter_rows']}",
        "# HELP narrative_collector_runs_24h Collector runs over the past 24 hours",
        "# TYPE narrative_collector_runs_24h gauge",
        f"narrative_collector_runs_24h {runs['total_runs']}",
        "# HELP narrative_collector_failures_24h Failed collector runs over the past 24 hours",
        "# TYPE narrative_collector_failures_24h gauge",
        f"narrative_collector_failures_24h {runs['failed_runs']}",
        "# HELP narrative_alerts_active Active alert count",
        "# TYPE narrative_alerts_active gauge",
        f"narrative_alerts_active {len(snapshot['alerts'])}",
        "# HELP narrative_audit_events_24h Audit events over the past 24 hours",
        "# TYPE narrative_audit_events_24h gauge",
        f"narrative_audit_events_24h {audit['total_events']}",
        "# HELP narrative_audit_denied_events_24h Denied audit events over the past 24 hours",
        "# TYPE narrative_audit_denied_events_24h gauge",
        f"narrative_audit_denied_events_24h {audit['denied_events']}",
        "# HELP narrative_workers_known Total known worker heartbeats",
        "# TYPE narrative_workers_known gauge",
        f"narrative_workers_known {workers['workers']}",
        "# HELP narrative_workers_degraded Workers not reporting healthy status",
        "# TYPE narrative_workers_degraded gauge",
        f"narrative_workers_degraded {workers['degraded_workers']}",
        "# HELP narrative_worker_leases_active Active worker lease count",
        "# TYPE narrative_worker_leases_active gauge",
        f"narrative_worker_leases_active {workers['active_leases']}",
        "# HELP narrative_embedding_semantic_active 1 when semantic embeddings are active, 0 during hash fallback",
        "# TYPE narrative_embedding_semantic_active gauge",
        f"narrative_embedding_semantic_active {1 if embedding_runtime.get('semantic_active') else 0}",
        "# HELP narrative_cib_detection_active 1 when CIB detection is active, 0 when skipped",
        "# TYPE narrative_cib_detection_active gauge",
        f"narrative_cib_detection_active {1 if embedding_runtime.get('cib_detection_active') else 0}",
        "# HELP narrative_runtime_profile Runtime profile flags",
        "# TYPE narrative_runtime_profile gauge",
        (
            "narrative_runtime_profile"
            f'{{app_env="{runtime["app_env"]}",database_backend="{runtime["database_backend"]}",'
            f'queue_backend="{runtime["queue_backend"]}",dashboard_host="{runtime["dashboard_host"]}"}} 1'
        ),
        "# HELP narrative_queue_depth Queue depth by queue name",
        "# TYPE narrative_queue_depth gauge",
    ]
    for queue_name, depth in metrics["queue_depth"].items():
        lines.append(f'narrative_queue_depth{{queue_name="{queue_name}"}} {depth}')

    # CIB metrics
    cib = snapshot.get("cib", {})
    lines += [
        "# HELP narrative_cib_flagged_events Events flagged as coordinated inauthentic behavior",
        "# TYPE narrative_cib_flagged_events gauge",
        f"narrative_cib_flagged_events {cib.get('flagged_events', 0)}",
        "# HELP narrative_cib_avg_score Average CIB score across scored events",
        "# TYPE narrative_cib_avg_score gauge",
        f"narrative_cib_avg_score {cib.get('avg_cib_score', 0.0)}",
    ]

    # Source reliability metrics
    rel = snapshot.get("source_reliability", {})
    tiers = rel.get("tiers", {})
    lines += [
        "# HELP narrative_sources_scored Total sources with reliability scores",
        "# TYPE narrative_sources_scored gauge",
        f"narrative_sources_scored {rel.get('total_sources_scored', 0)}",
    ]
    for tier, count in tiers.items():
        lines.append(f'narrative_source_reliability_tier{{tier="{tier}"}} {count}')

    # NTI metrics
    nti = snapshot.get("nti", {})
    lines += [
        "# HELP narrative_nti_total_scored Total narratives with NTI scores",
        "# TYPE narrative_nti_total_scored gauge",
        f"narrative_nti_total_scored {nti.get('total_scored', 0)}",
        "# HELP narrative_nti_avg_score Average NTI score across all scored narratives",
        "# TYPE narrative_nti_avg_score gauge",
        f"narrative_nti_avg_score {nti.get('avg_nti', 0.0)}",
    ]
    for tier, count in (nti.get("tiers") or {}).items():
        lines.append(f'narrative_nti_tier_count{{tier="{tier}"}} {count}')

    # Campaign metrics
    camp = snapshot.get("campaigns", {})
    lines += [
        "# HELP narrative_campaigns_total Total tracked narrative campaigns",
        "# TYPE narrative_campaigns_total gauge",
        f"narrative_campaigns_total {camp.get('total', 0)}",
        "# HELP narrative_campaigns_critical CRITICAL-tier active campaigns",
        "# TYPE narrative_campaigns_critical gauge",
        f"narrative_campaigns_critical {camp.get('critical', 0)}",
    ]
    for status, count in (camp.get("statuses") or {}).items():
        lines.append(f'narrative_campaign_status{{status="{status}"}} {count}')

    lines += [
        "# HELP narrative_classifier_pct_neutral_24h Percentage of classified rows with neutral sentiment over 24h",
        "# TYPE narrative_classifier_pct_neutral_24h gauge",
        f"narrative_classifier_pct_neutral_24h {classifier_drift.get('pct_neutral', 0.0)}",
        "# HELP narrative_classifier_pct_low_risk_24h Percentage of classified rows with low risk over 24h",
        "# TYPE narrative_classifier_pct_low_risk_24h gauge",
        f"narrative_classifier_pct_low_risk_24h {classifier_drift.get('pct_low_risk', 0.0)}",
        "# HELP narrative_llm_tokens_total Total LLM tokens consumed by model/day/type for this process",
        "# TYPE narrative_llm_tokens_total counter",
    ]

    for day, models in llm_usage.items():
        for model, counts in models.items():
            escaped_model = model.replace('"', '\\"')
            lines.append(
                f'narrative_llm_tokens_total{{day="{day}",model="{escaped_model}",type="prompt"}} {counts.get("prompt_tokens", 0)}'
            )
            lines.append(
                f'narrative_llm_tokens_total{{day="{day}",model="{escaped_model}",type="completion"}} {counts.get("completion_tokens", 0)}'
            )
            lines.append(
                f'narrative_llm_tokens_total{{day="{day}",model="{escaped_model}",type="total"}} {counts.get("total_tokens", 0)}'
            )

    return "\n".join(lines) + "\n"


def write_monitoring_snapshot(path=None) -> str:
    settings = get_settings()
    output_path = settings.monitoring_output_path if path is None else path
    snapshot = build_monitoring_snapshot()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=2)
    return str(output_path)


def publish_alerts() -> dict:
    settings = get_settings()
    snapshot = build_monitoring_snapshot()
    alerts = snapshot["alerts"]
    delivered = 0

    settings.alert_output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.alert_output_path, "a", encoding="utf-8") as handle:
        for alert in alerts:
            record = {
                "generated_at": snapshot["generated_at"],
                "runtime_profile": snapshot["runtime_profile"],
                "alert": alert,
            }
            handle.write(json.dumps(record) + "\n")
            delivered += 1

    # Webhook — only push CRITICAL + WARNING alerts, structured Slack-compatible payload
    critical_alerts = [a for a in alerts if a.get("severity") == "critical"]
    warning_alerts  = [a for a in alerts if a.get("severity") == "warning"]
    push_alerts     = critical_alerts or warning_alerts   # CRITICAL first, else WARNING

    webhook_delivered = False
    if push_alerts and settings.alert_webhook_url:
        try:
            payload = _build_webhook_payload(push_alerts, snapshot)
            response = post(settings.alert_webhook_url, json=payload)
            response.raise_for_status()
            webhook_delivered = True
            logger.info(
                "Webhook delivered %d alert(s) (%d critical, %d warning)",
                len(push_alerts), len(critical_alerts), len(warning_alerts),
            )
        except Exception as exc:
            logger.warning("Alert webhook delivery failed: %s", exc)
            return {
                "delivered": delivered,
                "webhook_delivered": False,
                "error": str(exc),
                "alerts": alerts,
            }

    return {
        "delivered": delivered,
        "webhook_delivered": webhook_delivered,
        "critical_pushed": len(critical_alerts),
        "alerts": alerts,
    }


def _build_webhook_payload(alerts: list, snapshot: dict) -> dict:
    """Build a structured, Slack-compatible webhook payload.

    Compatible with:
      - Slack Incoming Webhooks (text + attachments)
      - Generic webhook receivers (full JSON)
      - PagerDuty event API (maps severity field)
    """
    _severity_emoji = {"critical": ":rotating_light:", "warning": ":warning:", "info": ":information_source:"}
    _severity_color = {"critical": "#dc2626", "warning": "#f97316", "info": "#3b82f6"}

    top = alerts[0]
    severity = top.get("severity", "warning")

    # Slack attachment blocks
    attachments = []
    for a in alerts[:5]:   # cap at 5 to avoid Slack message limits
        attachments.append({
            "color": _severity_color.get(a.get("severity", "warning"), "#888"),
            "title": f"{_severity_emoji.get(a.get('severity','warning'),'')} [{a.get('severity','').upper()}] {a.get('category','').replace('_',' ').title()}",
            "text": a.get("message", ""),
            "footer": f"Narrative-OS | {snapshot.get('generated_at', '')[:19]}Z",
        })

    nti  = snapshot.get("nti", {})
    camp = snapshot.get("campaigns", {})

    return {
        # Slack-compatible top-level text
        "text": (
            f"{_severity_emoji.get(severity,'')} *Narrative-OS Alert* — "
            f"{len([a for a in alerts if a.get('severity')=='critical'])} CRITICAL, "
            f"{len([a for a in alerts if a.get('severity')=='warning'])} WARNING"
        ),
        "attachments": attachments,
        # Full structured payload for generic receivers
        "meta": {
            "generated_at": snapshot.get("generated_at"),
            "nti_critical_count": nti.get("tiers", {}).get("CRITICAL", 0),
            "nti_avg_score": nti.get("avg_nti", 0.0),
            "active_campaigns": camp.get("statuses", {}).get("ACTIVE", 0),
            "critical_campaigns": camp.get("critical", 0),
        },
        "alerts": alerts,
    }
