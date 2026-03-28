# Narrative OS

Narrative intelligence and counter-narrative deployment platform. Detects hostile narratives across 25+ internet sources, scores them with a composite threat index, generates counter-content in 7 formats, routes it through analyst approval, publishes to live channels, and measures ROI.

```
IDENTIFY → MANIPULATE → DEPLOY → MEASURE
```

**Current state (March 2026):** All milestones complete. Phase 5 (production hardening), Phase 6 (ontology), and Phase 7 (deployment architecture, control plane, federation governance) complete. Schema v49. 80+ API endpoints. Classified by Chief Architecture as *"distributed intelligence infrastructure with sovereign control and governed federation."*

## Setup

1. Create or reuse the local virtual environment.
2. Copy `.env.example` to `.env`.
3. Fill in `OPENROUTER_API_KEY`.
4. Optionally set `HF_TOKEN` for higher Hugging Face download limits.

Environment profiles are also available via:
- `.env.local.example`
- `.env.dev.example`
- `.env.prod.example`

## Standard Commands

Use the project virtual environment directly through the PowerShell wrappers below. This avoids interpreter mismatches.

### Install dependencies

```powershell
.\scripts\install.ps1
```

### Run the pipeline

```powershell
.\scripts\run_pipeline.ps1
```

or for a specific environment:

```powershell
.\scripts\run_pipeline.ps1 -AppEnv dev
```

### Run the dashboard

```powershell
.\scripts\run_dashboard.ps1
```

### Run the API

```powershell
.\scripts\run_api.ps1 -AppEnv dev
```

### Run tests

```powershell
.\scripts\test.ps1
```

### Run health check

```powershell
.\scripts\health_check.ps1
```

### Run Postgres smoke test

```powershell
.\scripts\postgres_smoke_test.ps1 -AppEnv dev
```

### Run security audit

```powershell
.\scripts\security_audit.ps1
```

### Prepare environment profile

```powershell
.\scripts\prepare_env.ps1 -AppEnv dev
```

`test.ps1` runs the full pytest suite (58 test files, 359 passing tests). Coverage is enforced at ≥50% on `app/`. HTML coverage report written to `htmlcov/`.

## Environment Variables

- `OPENROUTER_API_KEY`: required for LLM-backed pipeline steps.
- `APP_ENV`: runtime profile, one of `local`, `dev`, `prod`.
- `DATABASE_BACKEND`: `sqlite` or `postgres`.
- `DATABASE_URL`: required when `DATABASE_BACKEND=postgres`.
- `HF_TOKEN`: optional, removes unauthenticated Hugging Face Hub warnings and improves rate limits.
- `OPENROUTER_MODEL`: overrides the default OpenRouter model.
- `DATABASE_PATH`: SQLite database file path.
- `LOG_DIR`: directory for application logs.
- `REQUEST_TIMEOUT_SECONDS`: default timeout for outbound HTTP requests.
- `REQUEST_RETRY_ATTEMPTS`: number of retry attempts for outbound HTTP requests.
- `REQUEST_RETRY_BACKOFF_SECONDS`: linear backoff base for outbound HTTP retries.
- `DB_STATEMENT_TIMEOUT_MS`: database statement timeout and SQLite busy timeout in milliseconds.
- `COLLECTOR_MAX_WORKERS`: number of concurrent ingestion workers.
- `LOG_LEVEL`: one of `DEBUG`, `INFO`, `WARNING`, `ERROR`.
- `NEWSAPI_KEY`: optional key for the NewsAPI collector.
- `MEDIASTACK_KEY`: optional key for the MediaStack collector.
- `EMBEDDING_MODEL_NAME`: Hugging Face model id for embeddings.
- `EMBEDDING_MODEL_PATH`: optional local model directory to use instead of downloading.
- `EMBEDDING_OFFLINE`: if `true`, forces offline Hugging Face/transformers behavior.
- `EMBEDDING_FALLBACK_MODE`: `hash` enables deterministic local fallback embeddings if model loading fails.
- `QUEUE_BACKEND`: `memory`, `database`, `sqlite`, or `noop`. `database` is the preferred durable queue setting and works with the configured DB backend. `sqlite` remains as a compatibility alias.
- `QUEUE_REDIS_URL`: required when `QUEUE_BACKEND=redis`.
- `DASHBOARD_USERNAME`: required for `dev` and `prod` dashboard access.
- `DASHBOARD_PASSWORD`: required for `dev` and `prod` dashboard access.
- `DASHBOARD_HOST`: expected runtime host for dashboard safety checks.
- `DASHBOARD_SESSION_TTL_MINUTES`: dashboard session lifetime before re-authentication.
- `API_VIEWER_KEY`: optional API key for read-only API access.
- `API_ADMIN_KEY`: optional API key for admin-only API access.
- `ALERT_FAILED_RUNS_THRESHOLD`: run-failure threshold for warnings.
- `ALERT_UNCLASSIFIED_THRESHOLD`: pending-analysis threshold for warnings.
- `ALERT_WEBHOOK_URL`: optional webhook destination for alert payloads.
- `ALERT_OUTPUT_PATH`: JSONL alert sink written by `publish_alerts.py`.
- `MONITORING_OUTPUT_PATH`: JSON monitoring snapshot written by `export_metrics.py`.
- `NOS_VERSION`: version string reported by this node in control plane heartbeats.
- `NOS_NODE_NAME`: human-readable node name shown in the fleet registry.
- `HUB_URL`: upstream hub URL for control plane registration and heartbeats. Absent = this node is the hub.
- `NOS_HEARTBEAT_INTERVAL`: seconds between heartbeats (default: 60).
- `OPA_URL`: URL of OPA sidecar for policy evaluation (e.g. `http://localhost:8181`). Absent = in-process Python fallback.
- `NOS_FEDERATION_ENDPOINT`: this node's publicly reachable URL for federation handshakes.
- `FEDERATION_ENDPOINT`: peer NOS instance URL for legacy opt-in federation signal push.
- `FEDERATION_SECRET`: shared HMAC secret for legacy federation signal signing.
- `FEDERATION_INSTANCE_ID`: unique instance identifier for legacy federation config.

## Quality Gates

- `.\scripts\test.ps1` performs a local syntax smoke check.
- `pytest` now enforces coverage and runs smoke tests for config validation, DB initialization, worker queue flow, collector resilience, schema validation, API auth, and dead-letter persistence.
- `.\scripts\postgres_smoke_test.ps1` performs a live write/read check when `DATABASE_BACKEND=postgres` and `DATABASE_URL` points at a reachable Postgres instance.
- `venv\Scripts\python.exe scripts\validate_backup.py` validates backup/restore integrity for SQLite-backed environments and records results to `logs/backup_validation.jsonl`.
- `python scripts/security_audit.py` and `pip-audit` provide repository and dependency security checks.
- GitHub Actions now runs lint, full `pytest`, dependency audit, SQLite health/backup validation, Postgres smoke verification, and syntax compilation on every push and pull request, plus a scheduled weekly security audit.

## Observability

- `.\scripts\health_check.ps1` reports config, DB status, collector loadability, embedding readiness, and system metrics.
- `.\scripts\export_metrics.ps1` writes JSON and Prometheus-style monitoring snapshots.
- `.\scripts\publish_alerts.ps1` writes active alerts to a local JSONL sink and optionally posts them to a webhook.
- Logs now include `trace`, `span`, and `corr` identifiers for pipeline correlation.
- Queue depth and dead-letter counts are included in the metrics snapshot.
- The dashboard now includes a `System Overview` section with activity counts and top sources.
- The pipeline logs worker startup and an ingestion summary for each run.

## Deployment

NOS runs identically across five deployment modes — selected by environment variables, not code changes:

| Mode | How to run | LLM backend | Storage |
|------|-----------|-------------|---------|
| SaaS / cloud | `docker compose up` | OpenRouter | Postgres + Redis |
| VPC | Helm `values-vpc.yaml` | OpenRouter / internal | Postgres |
| On-premises | `scripts/install_onprem.sh` | OpenRouter or Ollama | Postgres |
| Air-gap | `docker compose -f docker-compose.airgap.yml up` | Ollama (local) | Postgres |
| Edge | `docker compose -f docker-compose.edge.yml up` | Ollama | SQLite |

- Use [docs/operations/DEPLOYMENT.md](docs/operations/DEPLOYMENT.md) as the deployment guide.
- Use [docs/operations/RUNBOOK.md](docs/operations/RUNBOOK.md) for pre-deploy checks and operational verification.
- See [docs/architecture/CONTROL_PLANE_AND_FEDERATION.md](docs/architecture/CONTROL_PLANE_AND_FEDERATION.md) for the control plane and federation architecture.
- Run `.\scripts\security_audit.ps1` before shipping changes or deploying to a new environment.
- For shared environments, prefer `QUEUE_BACKEND=database` over `memory`.
- `DATABASE_BACKEND=postgres` is fully supported with connection pooling via `psycopg_pool`. Schema migrations run identically on both backends. Validate with `scripts/postgres_smoke_test.ps1` before production use.

## API

80+ REST endpoints on FastAPI with role-based auth, rate limiting, and full OpenAPI docs at `/docs`.

Key endpoint groups:
- **Events & pipeline:** `GET /api/v1/events`, `GET /api/v1/runs`, `POST /api/v1/admin/pipeline/trigger`
- **Narratives & intelligence:** `GET /api/v1/narratives`, `GET /api/v1/narratives/{id}/brief`, `GET /api/v1/narratives/{id}/brief/pdf`, `POST /api/v1/narratives/{id}/feedback`
- **Actors:** `GET /api/v1/actors`, `GET /api/v1/actors/network`
- **Ontology / search:** `GET /api/v1/ontology/search`, `GET /api/v1/ontology/emerging`, `GET /api/v1/ontology/graph/stats`
- **Deployment & approval:** `POST /api/v1/responses/{id}/approve`, `GET /api/v1/deployment/status`
- **Control plane:** `POST /api/v1/control/register`, `POST /api/v1/control/heartbeat`, `GET /api/v1/control/status`, `POST /api/v1/control/upgrade`, `POST /api/v1/control/rollback`, `GET /api/v1/control/operations/pending`
- **Policy runtime:** `POST /api/v1/admin/policy/push`, `GET /api/v1/admin/policy/active`, `GET /api/v1/admin/policy/drift`
- **Federation:** `POST /api/v1/federation/handshake/initiate`, `GET /api/v1/federation/peers`, `POST /api/v1/federation/signal`, `GET /api/v1/federation/topology`
- **Audit & integrity:** `GET /api/v1/admin/audit/verify-chain`, `GET /api/v1/lineage/{type}/{id}`
- **Operations:** `GET /api/v1/health`, `GET /api/v1/workers`, `GET /api/v1/dead-letters`, `GET /api/v1/metrics`

Auth: HTTP Basic (dashboard credentials) or `X-API-Key` header. Viewer key = read-only; admin key = full access including deployment triggers, control plane operations, and federation management.

## Documentation

Documentation is organized by purpose under [`docs/`](docs/DOCUMENTATION_INDEX.md). See the [Documentation Index](docs/DOCUMENTATION_INDEX.md) for the full map, [CONTRIBUTING.md](CONTRIBUTING.md) for documentation governance rules and PR expectations, and [docs/DOCUMENTATION_STANDARDS.md](docs/DOCUMENTATION_STANDARDS.md) for document-writing standards.

Quick links:

| Purpose | Document |
|---|---|
| API usage and flows | [docs/product/API_QUICKSTART.md](docs/product/API_QUICKSTART.md) |
| Analyst workflow | [docs/product/ANALYST_GUIDE.md](docs/product/ANALYST_GUIDE.md) |
| Deployment guide | [docs/operations/DEPLOYMENT.md](docs/operations/DEPLOYMENT.md) |
| Runbook and pre-deploy checks | [docs/operations/RUNBOOK.md](docs/operations/RUNBOOK.md) |
| Incident response | [docs/operations/INCIDENT_RESPONSE.md](docs/operations/INCIDENT_RESPONSE.md) |
| Architecture and ontology | [docs/architecture/ONTOLOGY_ROADMAP.md](docs/architecture/ONTOLOGY_ROADMAP.md) |
| Security and compliance | [docs/security/SOC2_READINESS.md](docs/security/SOC2_READINESS.md) |
| SLA and service targets | [docs/security/SLA.md](docs/security/SLA.md) |
| Active roadmap | [docs/planning/ROADMAP.md](docs/planning/ROADMAP.md) |
| Execution plan | [docs/planning/EXECUTION_PLAN.md](docs/planning/EXECUTION_PLAN.md) |
| Leadership status (2026-03-22) | [docs/status/CTO_STATUS_REPORT_2026-03-22.md](docs/status/CTO_STATUS_REPORT_2026-03-22.md) |
| Control plane & federation architecture | [docs/architecture/CONTROL_PLANE_AND_FEDERATION.md](docs/architecture/CONTROL_PLANE_AND_FEDERATION.md) |
