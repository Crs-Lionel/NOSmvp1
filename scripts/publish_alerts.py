"""
Publish Narrative OS alerts to the configured webhook and/or log file.

Usage:
    python scripts/publish_alerts.py                    # fire only if CRITICAL alerts exist
    python scripts/publish_alerts.py --dry-run          # build payload, print it, do NOT send
    python scripts/publish_alerts.py --force-fire       # send even if no CRITICAL alerts
    python scripts/publish_alerts.py --dry-run --force-fire  # print what would be sent
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.monitoring import publish_alerts
from app.services.alerting import get_alert_summary, _fire_webhook, _append_to_alert_log
from datetime import datetime, timezone


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish Narrative OS alerts")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build alert payload and print it without sending to webhook or email",
    )
    parser.add_argument(
        "--force-fire",
        action="store_true",
        help="Send webhook even when no CRITICAL alerts exist (useful for testing connectivity)",
    )
    args = parser.parse_args()

    summary = get_alert_summary()

    from datetime import datetime, timezone
    payload = {
        "fired_at": datetime.now(timezone.utc).isoformat(),
        "critical_count": summary["critical"],
        "warning_count": summary["warning"],
        "info_count": summary["info"],
        "alerts": summary["alerts"],
        "source": "publish_alerts.py",
        "dry_run": args.dry_run,
        "force_fired": args.force_fire,
    }

    print(json.dumps(payload, indent=2))

    if args.dry_run:
        print("\n[dry-run] Payload shown above. Nothing was sent.")
        return

    # Always append to JSONL log
    _append_to_alert_log(payload)
    print(f"\nAppended to alert log.")

    should_fire = summary["critical"] > 0 or args.force_fire
    if should_fire:
        success = _fire_webhook(payload)
        if success:
            print("Webhook fired successfully.")
        else:
            print("Webhook failed or not configured. Check ALERT_WEBHOOK_URL in .env.")
    else:
        print(f"No CRITICAL alerts ({summary['warning']} warnings). Use --force-fire to send anyway.")


if __name__ == "__main__":
    main()
