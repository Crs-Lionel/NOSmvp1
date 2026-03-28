"""
SLA Compliance Report for Narrative OS.

Reads run history from the database and computes uptime and SLA compliance
for the specified period. Writes a JSON report to logs/sla_report.json.

Usage:
    python scripts/sla_report.py                   # last 30 days
    python scripts/sla_report.py --days 7
    python scripts/sla_report.py --output my_report.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description="Generate Narrative OS SLA compliance report")
    parser.add_argument("--days", type=int, default=30, help="Number of past days to analyse")
    parser.add_argument("--output", default="logs/sla_report.json")
    args = parser.parse_args()

    from app.storage.run_history_repository import get_run_summary, get_recent_failures
    from app.storage.worker_state_repository import get_worker_state
    from app.storage.dead_letter_repository import get_dead_letter_count

    now = datetime.now(timezone.utc)
    period_start = now - timedelta(days=args.days)
    total_minutes = args.days * 24 * 60

    # ── Pipeline uptime ────────────────────────────────────────────────────────
    run_summary = get_run_summary(hours=args.days * 24)
    total_runs = run_summary.get("total_runs", 0)
    failed_runs = run_summary.get("failed_runs", 0)
    successful_runs = total_runs - failed_runs

    # Estimate downtime: each failed run = up to 15 min gap (conservative estimate)
    # Real calculation would require consecutive failure detection — this is an approximation
    estimated_downtime_minutes = failed_runs * 15
    pipeline_uptime_pct = round(
        max(0, total_minutes - estimated_downtime_minutes) / total_minutes * 100, 2
    )

    pipeline_sla_met = pipeline_uptime_pct >= 99.0

    # ── Worker heartbeat staleness ─────────────────────────────────────────────
    try:
        worker_states = get_worker_state()
        stale_workers = []
        for w in (worker_states if isinstance(worker_states, list) else []):
            heartbeat = w.get("heartbeat_at")
            if heartbeat:
                try:
                    from dateutil import parser as dateutil_parser
                    hb_dt = dateutil_parser.parse(str(heartbeat))
                    if hb_dt.tzinfo is None:
                        hb_dt = hb_dt.replace(tzinfo=timezone.utc)
                    age_minutes = (now - hb_dt).total_seconds() / 60
                    if age_minutes > 10:
                        stale_workers.append({"worker": w.get("worker_name"), "age_minutes": round(age_minutes)})
                except Exception:
                    pass
    except Exception:
        stale_workers = []

    # ── Dead letter queue ──────────────────────────────────────────────────────
    dead_letter_count = get_dead_letter_count()

    # ── Recent failures ────────────────────────────────────────────────────────
    try:
        failures_df = get_recent_failures(limit=10)
        if hasattr(failures_df, "to_dict"):
            recent_failures = failures_df.to_dict(orient="records")
        else:
            recent_failures = []
    except Exception:
        recent_failures = []

    # ── Detection latency estimate ─────────────────────────────────────────────
    # Without real event timestamps vs. detection timestamps, we compute the
    # average run interval as a proxy for detection latency.
    avg_run_interval_minutes = None
    if total_runs > 1 and args.days > 0:
        avg_run_interval_minutes = round((args.days * 24 * 60) / total_runs, 1)

    detection_sla_met = avg_run_interval_minutes is not None and avg_run_interval_minutes <= 60

    # ── SLA credit calculation ─────────────────────────────────────────────────
    api_uptime_pct = pipeline_uptime_pct  # Use same estimate until we have real probe data
    credit_pct = 0
    if api_uptime_pct < 98.0:
        credit_pct = 50
    elif api_uptime_pct < 99.0:
        credit_pct = 25
    elif api_uptime_pct < 99.5:
        credit_pct = 10

    report = {
        "generated_at": now.isoformat(),
        "period_days": args.days,
        "period_start": period_start.isoformat(),
        "period_end": now.isoformat(),
        "total_analysis_minutes": total_minutes,
        "pipeline": {
            "total_runs": total_runs,
            "successful_runs": successful_runs,
            "failed_runs": failed_runs,
            "estimated_downtime_minutes": estimated_downtime_minutes,
            "uptime_pct": pipeline_uptime_pct,
            "sla_target_pct": 99.0,
            "sla_met": pipeline_sla_met,
        },
        "api": {
            "uptime_pct": api_uptime_pct,
            "sla_target_pct": 99.5,
            "sla_met": api_uptime_pct >= 99.5,
            "note": "API uptime is estimated from pipeline run data. Deploy a dedicated HTTP prober for accurate measurement.",
        },
        "detection_latency": {
            "avg_run_interval_minutes": avg_run_interval_minutes,
            "sla_target_minutes": 60,
            "sla_met": detection_sla_met,
        },
        "dead_letter_queue": {
            "current_depth": dead_letter_count,
            "threshold_warning": 10,
            "threshold_critical": 50,
        },
        "stale_workers": stale_workers,
        "recent_failures_sample": recent_failures[:5],
        "credit_applicable": credit_pct > 0,
        "credit_pct": credit_pct,
        "overall_sla_met": pipeline_sla_met and api_uptime_pct >= 99.5 and detection_sla_met,
    }

    # ── Print summary ──────────────────────────────────────────────────────────
    print(f"\nNarrative OS — SLA Report ({args.days} days)")
    print(f"  Period         : {period_start.strftime('%Y-%m-%d')} → {now.strftime('%Y-%m-%d')}")
    print(f"\n  Pipeline uptime: {pipeline_uptime_pct}%  (SLA: 99.0%)  {'PASS' if pipeline_sla_met else 'FAIL'}")
    print(f"  API uptime     : {api_uptime_pct}%  (SLA: 99.5%)  {'PASS' if api_uptime_pct >= 99.5 else 'FAIL'}")
    print(f"  Detection SLA  : avg run interval {avg_run_interval_minutes}min  (SLA: ≤60min)  "
          f"{'PASS' if detection_sla_met else 'FAIL'}")
    print(f"\n  Total runs     : {total_runs}  (failed: {failed_runs})")
    print(f"  Dead letters   : {dead_letter_count}")
    print(f"  Stale workers  : {len(stale_workers)}")
    if credit_pct:
        print(f"\n  Credit due     : {credit_pct}% (API uptime {api_uptime_pct}% below SLA)")
    else:
        print(f"\n  Credit due     : None (all SLAs met)")
    print(f"\n  Overall SLA    : {'PASS' if report['overall_sla_met'] else 'FAIL'}")

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport saved: {out}\n")


if __name__ == "__main__":
    main()
