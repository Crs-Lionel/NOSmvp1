"""Prove the approval and deployment loop through the live API surface."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prove the deployment loop through the live API.")
    parser.add_argument("--api-url", required=True, help="Base API URL, e.g. http://localhost:8000")
    parser.add_argument("--admin-key", required=True, help="API admin key")
    parser.add_argument("--webhook-url", default="", help="Expected webhook URL configured on the server")
    parser.add_argument("--channel", default="webhook", help="Channel to deploy, e.g. webhook or telegram")
    parser.add_argument("--database-path", default="", help="Optional SQLite DB path override for local proof")
    return parser.parse_args()


def _request_json(base_url: str, path: str, admin_key: str, *, method: str = "GET", body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        method=method,
        headers={
            "X-API-Key": admin_key,
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _seed_local_records(content: str):
    from app.storage.database import init_db
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    from app.storage.content_repository import create_content_format

    init_db()
    narrative_id = create_narrative_record(
        label="api-proof-narrative",
        posts=["Synthetic API proof post"],
        risk_level="HIGH",
    )
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text="Synthetic API proof response",
    )
    format_id = create_content_format(
        narrative_id=narrative_id,
        response_id=response_id,
        format_type="social_post",
        content=content,
        word_count=len(content.split()),
        char_count=len(content),
        quality_score=0.95,
    )
    if format_id is None:
        raise RuntimeError("Failed to create seeded content format")
    return narrative_id, format_id


def main() -> int:
    args = _parse_args()

    if args.database_path:
        import os

        os.environ["DATABASE_BACKEND"] = "sqlite"
        os.environ["DATABASE_PATH"] = args.database_path
        os.environ.setdefault("LOG_DIR", str(Path(args.database_path).parent / "logs"))

    health = _request_json(args.api_url, "/api/v1/health", args.admin_key)
    print(f"health_ok: metrics keys={list(health.get('metrics', {}).keys())[:3]}")

    channels = _request_json(args.api_url, "/api/v1/deployment/channels", args.admin_key)
    target_channel = next((item for item in channels["channels"] if item["channel_id"] == args.channel), None)
    if target_channel is None or not target_channel["ready"]:
        print(f"Channel {args.channel!r} is not ready on the target server", file=sys.stderr)
        return 1

    content = "API loop proof: approved synthetic counter-narrative payload."
    try:
        narrative_id, format_id = _seed_local_records(content)
    except Exception as exc:
        print(f"Failed to seed local records: {exc}", file=sys.stderr)
        return 1

    queue_payload = _request_json(args.api_url, "/api/v1/responses/approval-queue", args.admin_key)
    if not any(item["format_id"] == format_id for item in queue_payload["queue"]):
        print("Seeded format is not visible in approval queue", file=sys.stderr)
        return 1

    approve_payload = _request_json(
        args.api_url,
        f"/api/v1/responses/{format_id}/approve",
        args.admin_key,
        method="POST",
        body={"analyst_id": "prove-script", "note": "approved via api loop"},
    )
    if approve_payload.get("status") != "APPROVED":
        print("Approval call did not return APPROVED", file=sys.stderr)
        return 1

    deploy_payload = _request_json(
        args.api_url,
        f"/api/v1/narratives/{narrative_id}/deploy",
        args.admin_key,
        method="POST",
        body={"channel_filter": [args.channel]},
    )
    if args.channel not in deploy_payload.get("successful_channels", []):
        print(f"Deploy call did not report {args.channel!r} success", file=sys.stderr)
        return 1

    deployments = _request_json(args.api_url, "/api/v1/deployments", args.admin_key)
    record = next((item for item in deployments["items"] if item["narrative_id"] == narrative_id), None)
    if record is None:
        print("No deployment record found through API", file=sys.stderr)
        return 1

    print("API deployment proof")
    print(f"  narrative_id: {narrative_id}")
    print(f"  format_id: {format_id}")
    print(f"  successful_channels: {deploy_payload.get('successful_channels', [])}")
    if args.webhook_url:
        print(f"  expected_webhook_url: {args.webhook_url}")
    print("  deployment_record:")
    print(f"    channel: {record['channel']}")
    print(f"    deployment_status: {record['deployment_status']}")
    print(f"    created_at: {record['created_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
