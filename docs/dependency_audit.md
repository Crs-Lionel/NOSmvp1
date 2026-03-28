# NOS External Dependency Audit

Classification for air-gap and on-premises readiness.

| Category | Classification |
|---|---|
| **Required** | System cannot function without this dependency |
| **Optional** | Degrades gracefully; fallback exists |
| **Replaceable** | Can be substituted with a local equivalent |

---

## LLM / AI

| Dependency | Direction | Classification | Air-Gap Path |
|---|---|---|---|
| OpenRouter API (`openrouter.ai`) | Outbound | **Replaceable** | Set `LLM_PROVIDER=ollama`; point `OLLAMA_ENDPOINT` to local Ollama |
| HuggingFace model hub (sentence-transformers download) | Outbound | **Replaceable** | Bundle model in Docker image at build time (`SKIP_MODEL_DOWNLOAD=0`); set `EMBEDDING_OFFLINE=true` |
| Ollama (local LLM) | Inbound | Optional | Only needed when `LLM_PROVIDER=ollama`; runs fully offline |

---

## Data Collection (all collectors)

| Dependency | Direction | Classification | Air-Gap Path |
|---|---|---|---|
| RSS feeds (public URLs) | Outbound | Optional | Use `offline_feeds` config pointing to local mirror |
| NewsAPI (`newsapi.org`) | Outbound | Optional | Disable collector; no fallback needed |
| Reddit API | Outbound | Optional | Disable collector |
| YouTube Data API | Outbound | Optional | Disable collector |
| Twitter / X API | Outbound | Optional | Disable collector |
| Telegram (MTProto) | Outbound | Optional | Disable collector |
| GDELT | Outbound | Optional | Download GDELT CSV snapshots locally; point collector to file path |
| Google News (scrape) | Outbound | Optional | Disable collector |
| MediaStack API | Outbound | Optional | Disable collector |
| Wikipedia Events | Outbound | Optional | Disable collector |
| Wikidata SPARQL | Outbound | Optional | Use local Wikidata mirror |
| Instagram Graph API | Outbound | Optional | Disable collector |
| TikTok API | Outbound | Optional | Disable collector |

**Air-gap rule:** All collectors are optional. In air-gap mode, feed NOS via the REST API (`POST /api/v1/ingest`) from your own data sources.

---

## Infrastructure

| Dependency | Direction | Classification | Air-Gap Path |
|---|---|---|---|
| PostgreSQL | Local | **Required** (prod) | Bundle in docker-compose or K8s StatefulSet |
| Redis | Local | **Replaceable** | Set `QUEUE_BACKEND=memory` for single-node; set `QUEUE_BACKEND=db` for persistent fallback |
| SQLite | Local | **Replaceable** | Default for dev/edge; use Postgres in prod |
| Prometheus | Local | Optional | Disable; metrics still exposed on `/metrics` for other scrapers |
| Grafana | Local | Optional | Disable; use any Prometheus-compatible dashboard |
| Jaeger | Local | Optional | Disable; set `OTEL_EXPORTER_OTLP_ENDPOINT=` to skip tracing |
| Loki + Promtail | Local | Optional | Disable; logs still written to stdout/files |

---

## Secrets & Auth

| Dependency | Direction | Classification | Air-Gap Path |
|---|---|---|---|
| HashiCorp Vault | Local/Remote | **Replaceable** | Set `SECRETS_PROVIDER=env` for env-file fallback |
| AWS Secrets Manager | Remote | **Replaceable** | Set `SECRETS_PROVIDER=env` or `vault` |
| SMTP (email channel) | Outbound | Optional | Disable email channel adapter |

---

## Monitoring & Alerting

| Dependency | Direction | Classification | Air-Gap Path |
|---|---|---|---|
| Grafana Cloud | Outbound | Optional | Use local Grafana |
| PagerDuty / Slack alerts | Outbound | Optional | Configure `ALERT_WEBHOOK_URL` to internal endpoint |

---

## Deployment

| Dependency | Direction | Classification | Air-Gap Path |
|---|---|---|---|
| Docker Hub (image pulls) | Outbound | **Replaceable** | Pre-load images: `docker save` → transfer → `docker load` |
| Helm chart repo | Outbound | **Replaceable** | Use local `./helm/narrative-os` path |
| Terraform registry | Outbound | **Replaceable** | Use local module mirrors or offline provider mirror |
| k3s / kubeadm installer | Outbound | **Replaceable** | Download binary and install script in advance |

---

## Summary by Deployment Mode

| Dependency Type | SaaS | VPC | On-Prem | Air-Gap | Edge |
|---|---|---|---|---|---|
| OpenRouter LLM | ✓ | ✓ | Ollama | Ollama | Either |
| HuggingFace model | ✓ (runtime) | ✓ | Bundled | Bundled | Bundled |
| Collectors (internet) | All | All | Selective | None / push | Selective |
| Postgres | Managed | Managed | Self-hosted | Self-hosted | SQLite |
| Redis | Managed | Managed | Self-hosted | Self-hosted | In-process |
| Vault / SSM | SSM | Vault/SSM | Vault | Vault (local) | .env |
| Monitoring stack | Full | Full | Full | Prometheus only | None |

---

*Last updated: 2026-03-22*
