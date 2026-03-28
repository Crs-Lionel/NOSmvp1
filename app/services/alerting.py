import json
import smtplib
import urllib.request
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.config.settings import get_settings
from app.services.logger import get_logger
from app.storage.worker_state_repository import get_worker_state_summary
from app.storage.dead_letter_repository import get_dead_letter_count
from app.storage.metrics_repository import get_system_metrics
from app.storage.run_history_repository import get_recent_failures, get_run_summary

logger = get_logger("alerting")


def _get_classifier_drift_summary() -> dict:
    try:
        from app.services.tenant_context import tenant_clause
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        conn = connect()
        try:
            placeholder = "%s" if is_postgres() else "?"
            t_clause, t_params = tenant_clause(placeholder=placeholder)
            cutoff_iso = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
            compact = "REPLACE(LOWER(analysis), ' ', '')"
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
                return {"total": 0, "pct_neutral": 0.0, "pct_low_risk": 0.0}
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
        return {
            "total": total,
            "pct_neutral": round(int(dict(neutral_row)["cnt"]) / total, 4) if neutral_row else 0.0,
            "pct_low_risk": round(int(dict(low_row)["cnt"]) / total, 4) if low_row else 0.0,
        }
    except Exception:
        return {"total": 0, "pct_neutral": 0.0, "pct_low_risk": 0.0}


def get_alert_summary():
    settings = get_settings()
    metrics = get_system_metrics()
    run_summary = get_run_summary(hours=24)
    failures = get_recent_failures(limit=5)

    alerts = []

    # ── Operational alerts ────────────────────────────────────────────────────

    if run_summary["failed_runs"] >= settings.alert_failed_runs_threshold:
        alerts.append(
            {
                "severity": "warning",
                "category": "operational",
                "message": f"{run_summary['failed_runs']} collector failures in the last 24h",
            }
        )

    if metrics["unclassified_rows"] >= settings.alert_unclassified_threshold:
        alerts.append(
            {
                "severity": "warning",
                "category": "operational",
                "message": f"{metrics['unclassified_rows']} unclassified rows pending analysis",
            }
        )

    dead_letter_count = get_dead_letter_count()
    if dead_letter_count >= settings.alert_dead_letter_threshold:
        alerts.append(
            {
                "severity": "warning",
                "category": "operational",
                "message": f"{dead_letter_count} events in dead-letter queue — investigate processing failures",
            }
        )

    if settings.app_env in {"dev", "prod"} and settings.database_backend == "sqlite":
        alerts.append(
            {
                "severity": "warning",
                "category": "operational",
                "message": "SQLite is still configured for a non-local environment. Use Postgres for higher-scale deployment.",
            }
        )

    if settings.app_env in {"dev", "prod"} and settings.queue_backend == "memory":
        alerts.append(
            {
                "severity": "warning",
                "category": "operational",
                "message": "In-memory queues are still configured for a non-local environment. Use a durable queue backend.",
            }
        )

    worker_summary = get_worker_state_summary()
    if worker_summary.get("degraded_workers", 0) > 0:
        alerts.append(
            {
                "severity": "warning",
                "category": "operational",
                "message": f"{worker_summary['degraded_workers']} worker(s) are in degraded state",
            }
        )

    drift = _get_classifier_drift_summary()
    if drift["total"] > 0 and drift["pct_neutral"] >= settings.semantic_drift_neutral_pct_ceiling:
        alerts.append(
            {
                "severity": "warning",
                "category": "model_drift",
                "message": (
                    f"Classifier neutral rate is {drift['pct_neutral']:.0%} over the last 24h "
                    "(possible prompt/model drift)"
                ),
            }
        )
    if drift["total"] > 0 and drift["pct_low_risk"] >= settings.semantic_drift_low_risk_pct_ceiling:
        alerts.append(
            {
                "severity": "warning",
                "category": "model_drift",
                "message": (
                    f"Classifier low-risk rate is {drift['pct_low_risk']:.0%} over the last 24h "
                    "(possible prompt/model drift)"
                ),
            }
        )

    # ── NTI intelligence alerts ───────────────────────────────────────────────

    try:
        from app.intelligence.nti import list_nti_scores
        critical_scores = list_nti_scores(limit=10, min_tier="CRITICAL")
        if critical_scores:
            alerts.append(
                {
                    "severity": "critical",
                    "category": "narrative_intelligence",
                    "message": (
                        f"{len(critical_scores)} narrative(s) at CRITICAL threat level "
                        f"(NTI \u2265 75) \u2014 immediate counter-narrative action required"
                    ),
                    "narratives": [
                        {"narrative_id": s.get("narrative_id"), "nti_score": s.get("nti_score")}
                        for s in critical_scores[:3]
                    ],
                }
            )
        else:
            high_scores = list_nti_scores(limit=20, min_tier="HIGH")
            high_only = [s for s in high_scores if s.get("tier") == "HIGH"]
            if len(high_only) >= 3:
                alerts.append(
                    {
                        "severity": "warning",
                        "category": "narrative_intelligence",
                        "message": (
                            f"{len(high_only)} narratives at HIGH threat level \u2014 "
                            "elevated monitoring recommended"
                        ),
                    }
                )
    except Exception:
        pass

    # ── CIB coordination alerts ───────────────────────────────────────────────

    try:
        from app.intelligence.cib_detector import get_cib_flagged_events
        flagged = get_cib_flagged_events(limit=50, min_score=0.6)
        if flagged and len(flagged) >= 5:
            alerts.append(
                {
                    "severity": "critical",
                    "category": "coordination",
                    "message": (
                        f"{len(flagged)} events with HIGH CIB score (\u2265 0.6) detected \u2014 "
                        "coordinated inauthentic behavior campaign in progress"
                    ),
                }
            )
        elif flagged and len(flagged) >= 2:
            alerts.append(
                {
                    "severity": "warning",
                    "category": "coordination",
                    "message": (
                        f"{len(flagged)} events with elevated CIB score \u2014 "
                        "possible coordination, monitoring advised"
                    ),
                }
            )
    except Exception:
        pass

    # ── Campaign attribution alerts ───────────────────────────────────────────

    try:
        from app.intelligence.narrative_campaigns import get_campaign_threat_summary
        campaign_summary = get_campaign_threat_summary()
        if campaign_summary.get("has_critical"):
            top = campaign_summary.get("top_threat") or {}
            alerts.append(
                {
                    "severity": "critical",
                    "category": "campaign",
                    "message": (
                        f"CRITICAL campaign active: {top.get('attribution', 'Unknown campaign')} "
                        f"\u2014 {campaign_summary['active_campaigns']} campaign(s) tracked"
                    ),
                    "predicted_next_peak": top.get("predicted_next_peak"),
                }
            )
        elif campaign_summary.get("active_campaigns", 0) >= 2:
            alerts.append(
                {
                    "severity": "warning",
                    "category": "campaign",
                    "message": (
                        f"{campaign_summary['active_campaigns']} active narrative campaigns \u2014 "
                        "review campaign tracker for actor attribution"
                    ),
                }
            )
    except Exception:
        pass

    try:
        from app.services.prioritization_profiles import evaluate_threshold_alerts

        threshold_alerts = evaluate_threshold_alerts()
        for threshold_alert in threshold_alerts.get("alerts", [])[:10]:
            alerts.append(
                {
                    "severity": "warning",
                    "category": "threshold",
                    "message": (
                        f"{threshold_alert.get('category')} trigger on narrative "
                        f"{threshold_alert.get('narrative_id')}: {threshold_alert.get('reason')}"
                    ),
                    "narrative_id": threshold_alert.get("narrative_id"),
                }
            )
    except Exception:
        pass

    return {
        "alerts": alerts,
        "total": len(alerts),
        "critical": sum(1 for a in alerts if a["severity"] == "critical"),
        "warning": sum(1 for a in alerts if a["severity"] == "warning"),
        "info": sum(1 for a in alerts if a["severity"] == "info"),
        "recent_failures": failures.to_dict(orient="records") if hasattr(failures, "to_dict") else [],
    }


def _fire_webhook(payload: dict) -> bool:
    """POST alert payload to the configured webhook URL. Returns True on success."""
    settings = get_settings()
    webhook_url = settings.alert_webhook_url.strip()
    if not webhook_url:
        return False

    try:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            webhook_url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "narrative-os/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
            if status < 300:
                logger.info("Alert webhook fired successfully (HTTP %d)", status)
                return True
            else:
                logger.warning("Alert webhook returned HTTP %d", status)
                return False
    except Exception as exc:
        logger.warning("Alert webhook failed: %s", exc)
        return False


def _append_to_alert_log(payload: dict) -> None:
    """Append alert payload as a JSON line to the configured alert output path."""
    try:
        settings = get_settings()
        alert_path = settings.alert_output_path
        alert_path.parent.mkdir(parents=True, exist_ok=True)
        with alert_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload) + "\n")
    except Exception as exc:
        logger.debug("Alert log write failed: %s", exc)


def _fire_email_alert(subject: str, body_html: str) -> bool:
    """Send an HTML alert email via SMTP. Returns True on success.

    Reads SMTP config from settings:
        smtp_host, smtp_port, smtp_user, smtp_password, alert_email_to
    """
    settings = get_settings()
    smtp_host = getattr(settings, "smtp_host", "").strip()
    alert_email_to = getattr(settings, "alert_email_to", "").strip()

    if not smtp_host or not alert_email_to:
        logger.debug("Email alerting not configured (SMTP_HOST or ALERT_EMAIL_TO missing)")
        return False

    smtp_port = int(getattr(settings, "smtp_port", 587))
    smtp_user = getattr(settings, "smtp_user", "").strip()
    smtp_password = getattr(settings, "smtp_password", "").strip()
    from_addr = smtp_user or f"alerts@{smtp_host}"
    to_addrs = [a.strip() for a in alert_email_to.split(",") if a.strip()]

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = ", ".join(to_addrs)
    msg.attach(MIMEText(body_html, "html"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.ehlo()
            if smtp_port != 25:
                server.starttls()
                server.ehlo()
            if smtp_user and smtp_password:
                server.login(smtp_user, smtp_password)
            server.sendmail(from_addr, to_addrs, msg.as_string())
        logger.info("Alert email sent to %s", to_addrs)
        return True
    except Exception as exc:
        logger.warning("Alert email failed: %s", exc)
        return False


def check_and_fire_alerts() -> dict:
    """Evaluate current system state, log all alerts, and fire webhook for CRITICAL.

    Always appends to the alert JSONL log.
    Fires the webhook only when at least one CRITICAL alert is present.

    Returns the alert summary dict.
    """
    summary = get_alert_summary()

    if not summary["alerts"]:
        return summary

    payload = {
        "fired_at": datetime.now(timezone.utc).isoformat(),
        "critical_count": summary["critical"],
        "warning_count": summary["warning"],
        "alerts": summary["alerts"],
    }

    _append_to_alert_log(payload)

    if summary["critical"] > 0:
        logger.warning(
            "CRITICAL ALERT: %d critical threat(s) detected — firing webhook",
            summary["critical"],
        )
        _fire_webhook(payload)
        # Also fire email
        critical_items = [a for a in summary["alerts"] if a["severity"] == "critical"]
        alert_rows = "".join(
            f"<tr><td style='padding:8px;border-bottom:1px solid #eee'>"
            f"<strong style='color:#dc2626'>[{a['category'].upper()}]</strong> {a['message']}</td></tr>"
            for a in critical_items
        )
        body_html = f"""
        <html><body style='font-family:sans-serif;max-width:600px;margin:0 auto'>
        <h2 style='color:#dc2626'>&#x26A0; Narrative OS CRITICAL Alert</h2>
        <p><strong>{summary['critical']} CRITICAL threat(s)</strong> detected at
        {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</p>
        <table style='width:100%;border-collapse:collapse'>
        {alert_rows}
        </table>
        <p style='margin-top:24px;color:#666'>
        Open the <a href='http://localhost:8501'>Narrative OS Dashboard</a> to review and respond.
        </p>
        </body></html>
        """
        _fire_email_alert(
            subject=f"[CRITICAL] Narrative OS Alert — {summary['critical']} critical threat(s)",
            body_html=body_html,
        )
    else:
        logger.info(
            "Alert check: %d warning(s), no critical threats",
            summary["warning"],
        )

    return summary
