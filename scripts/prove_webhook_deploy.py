"""Prove the full webhook deployment loop against a real HTTP endpoint."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prove webhook deployment end to end.")
    parser.add_argument("--webhook-url", required=True, help="Target webhook URL.")
    parser.add_argument("--token", default="", help="Optional bearer token.")
    parser.add_argument("--secret", default="", help="Optional HMAC secret for X-Narrative-Signature.")
    parser.add_argument("--database-path", default="", help="Optional SQLite DB path override.")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()

    if args.database_path:
        os.environ["DATABASE_BACKEND"] = "sqlite"
        os.environ["DATABASE_PATH"] = args.database_path
        os.environ.setdefault("LOG_DIR", str(Path(args.database_path).parent / "logs"))

    os.environ["DEPLOY_WEBHOOK_URL"] = args.webhook_url
    if args.token:
        os.environ["DEPLOY_WEBHOOK_TOKEN"] = args.token
    if args.secret:
        os.environ["DEPLOY_WEBHOOK_SECRET"] = args.secret

    from app.storage.database import get_connection, init_db
    from app.storage.content_repository import create_content_format
    from app.storage.narrative_ops_repository import create_narrative_record, create_response_record
    from app.services.approval_queue import approve_format
    from app.deployment.deployment_engine import DeploymentEngine

    init_db()

    narrative_id = create_narrative_record(
        label='{"narrative_title":"Webhook Proof","narrative_description":"Synthetic reference deployment proof"}',
        posts=["Synthetic proof narrative for webhook deployment."],
        risk_level="CRITICAL",
    )
    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text="Synthetic generated response for webhook deployment proof.",
    )
    content = "Webhook proof: approved synthetic counter-narrative payload."
    format_id = create_content_format(
        narrative_id=narrative_id,
        response_id=response_id,
        format_type="social_post",
        content=content,
        word_count=len(content.split()),
        char_count=len(content),
        quality_score=0.99,
    )

    if format_id is None:
        print("Failed to create content format", file=sys.stderr)
        return 1

    if not approve_format(format_id, analyst_id="proof-script", note="Webhook proof approval"):
        print("Failed to approve content format", file=sys.stderr)
        return 1

    summary = DeploymentEngine().deploy(narrative_id=narrative_id, channel_filter=["webhook"])
    row = get_connection().execute(
        """
        SELECT narrative_id, response_id, channel, deployment_status, post_url, error_message, retry_count, idempotency_key
        FROM response_deployments
        WHERE narrative_id = ? AND channel = 'webhook'
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (narrative_id,),
    ).fetchone()

    if row is None:
        print("No webhook deployment record found", file=sys.stderr)
        return 1

    print("Webhook deployment proof")
    print(f"  narrative_id: {narrative_id}")
    print(f"  response_id: {response_id}")
    print(f"  format_id: {format_id}")
    print(f"  fully_successful: {summary.fully_successful}")
    print(f"  successful_channels: {summary.successful_channels}")
    print("  outbound_payload:")
    print(f"    narrative_id: {narrative_id}")
    print("    format_type: social_post")
    print(f"    content: {content}")
    print("  deployment_record:")
    print(f"    channel: {row['channel']}")
    print(f"    deployment_status: {row['deployment_status']}")
    print(f"    post_url: {row['post_url']}")
    print(f"    error_message: {row['error_message']}")
    print(f"    retry_count: {row['retry_count']}")
    print(f"    idempotency_key: {row['idempotency_key']}")

    if not summary.fully_successful or row["deployment_status"] != "sent":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
