# Deployment Guide

## Preflight

1. Prepare the target environment file with `.\scripts\prepare_env.ps1 -AppEnv <local|dev|prod>`.
2. Create or update `.env` for shared defaults only when needed.
3. Set `OPENROUTER_API_KEY` to a real value in the environment-specific file.
4. Set optional source keys only if you are enabling those collectors.
5. Decide whether embeddings should run in:
   - online mode with Hugging Face access
   - offline mode with `EMBEDDING_MODEL_PATH`
   - fallback mode with `EMBEDDING_FALLBACK_MODE=hash`
6. Set `DASHBOARD_PASSWORD` for `dev` and `prod`.
7. Set `DASHBOARD_USERNAME` and `DASHBOARD_SESSION_TTL_MINUTES` for shared environments.
8. Choose `DATABASE_BACKEND` and `QUEUE_BACKEND`.
9. Set `DB_STATEMENT_TIMEOUT_MS` and `LOG_LEVEL` to environment-appropriate values.
10. If using `QUEUE_BACKEND=redis`, set `QUEUE_REDIS_URL`.
11. If exposing the API, set `API_VIEWER_KEY` and `API_ADMIN_KEY`.

## Safe Local Run

```powershell
.\scripts\install.ps1
.\scripts\security_audit.ps1
.\scripts\health_check.ps1 -AppEnv local
.\scripts\run_pipeline.ps1 -AppEnv local
.\scripts\run_dashboard.ps1 -AppEnv local
```

## Environment Profiles

- `local`: developer workstation defaults, allows hash embedding fallback.
- `dev`: shared integration environment defaults and durable queue recommendations.
- `prod`: stricter runtime profile. Production validation rejects `EMBEDDING_FALLBACK_MODE=hash` and requires dashboard auth.

Example:

```powershell
.\scripts\prepare_env.ps1 -AppEnv dev
.\scripts\health_check.ps1 -AppEnv dev
.\scripts\run_pipeline.ps1 -AppEnv dev
```

## Security Checklist

- Never commit `.env`.
- Rotate any previously exposed API keys.
- Review `.\scripts\security_audit.ps1` output before deployment.
- Restrict outbound network access only to required providers.
- Prefer `EMBEDDING_MODEL_PATH` or `EMBEDDING_OFFLINE=true` in locked-down environments.

## Operations Checklist

- Run `.\scripts\health_check.ps1` after deployment.
- Run `.\scripts\run_api.ps1 -AppEnv <env>` if you need an external integration surface.
- Run `.\scripts\export_metrics.ps1` to materialize a monitoring snapshot for scraping or forwarding.
- Run `.\scripts\publish_alerts.ps1` to persist active alerts and optionally deliver them to a webhook.
- Review collector runs and failures in the dashboard `System Overview`.
- Review dead-letter events through the API or directly from the DB if worker failures appear.
- Prefer `API_VIEWER_KEY` for integrations and reserve admin credentials or `API_ADMIN_KEY` for operational tooling only.
- Review `/api/v1/audit` for auth activity and `/api/v1/workers` for heartbeat state when diagnosing production issues.
- In `QUEUE_BACKEND=redis`, check monitoring output for active worker leases to confirm distributed workers are coordinating correctly.
- Back up `narratives.db` regularly if using SQLite in production-like environments.
- Watch `logs/system.log` for collector failures, trace IDs, and embedding fallback warnings.

## Recommended Next Production Steps

- Move secrets into a real secret manager.
- Validate Postgres in a live environment before making it the default production backend.
- Replace the database-backed queue with a dedicated broker such as Redis, RabbitMQ, or SQS for multi-instance worker fleets.
- Wire `export_metrics` output into your monitoring stack and `publish_alerts` into your alert transport.
