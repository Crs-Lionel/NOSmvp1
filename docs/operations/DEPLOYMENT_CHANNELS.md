# Deployment Channels

This document defines the channel-adapter contract for live deployment.

## Reference Pattern

`webhook` is the reference implementation for all deployment channels:

- read credentials from `os.environ` at call time, not at module import time
- expose private helpers like `_url()`, `_token()`, `_secret()`
- publish through a single adapter method returning `PublishResult`
- include `X-Narrative-Signature` with HMAC-SHA256 when a `DEPLOY_*_SECRET` is configured
- record delivery via `DeploymentEngine` into `response_deployments`
- retain channel proof metadata in `delivery_proof_json` for audit and troubleshooting

## Environment Naming

Use channel-scoped environment variables:

- `DEPLOY_WEBHOOK_URL`
- `DEPLOY_WEBHOOK_TOKEN`
- `DEPLOY_WEBHOOK_SECRET`

Follow the same pattern for future adapters.

## Signature Pattern

When a channel supports a shared secret, sign the raw request body:

- header: `X-Narrative-Signature`
- value: `sha256=<hex digest>`
- algorithm: `HMAC-SHA256(secret, raw_body)`

This lets the receiver verify the payload came from Narrative OS.

## Adding a New Channel

1. Implement a `ChannelAdapter` subclass in `app/deployment/channels/`
2. Read env vars inside `can_publish()` / `publish()`
3. Return structured `PublishResult`
4. Add real transport tests where possible
5. Register the channel in `DeploymentEngine`
6. Prove the channel with a small operator script or runbook

## Preflight

Narrative OS now supports deployment preflight via:

- `GET /api/v1/deployment/preflight?narrative_id=<id>`
- `POST /api/v1/deployments/{deployment_id}/outcome`

Preflight should confirm:

- approved or explicitly selected formats exist
- at least one channel is ready
- blocked channels are identified before publish
- channel-fit recommendations are available by asset type

Use preflight before approvals or operator-triggered deployments when working in live environments.

Outcome ingestion can be used by:

- webhook callbacks
- operator-entered post-publication metrics
- downstream channel telemetry adapters

Recommended outcome fields:

- `reach_estimate`
- `deployment_status`
- `proof` JSON with channel-specific evidence such as engagement counts, message IDs, callback source, or measurement notes

## Proving Webhook

Run:

```powershell
venv\Scripts\python.exe scripts\prove_webhook_deploy.py --webhook-url http://127.0.0.1:8080/hook
```

Success criteria:

- script exits `0`
- output shows `fully_successful: True`
- `response_deployments` contains a `sent` row for channel `webhook`
- receiver confirms the POST payload and, if configured, the signature header
