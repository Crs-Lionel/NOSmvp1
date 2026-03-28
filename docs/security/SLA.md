# Narrative OS — Service Level Agreement (SLA)

**Document version:** 1.0
**Effective date:** 2026-03-19
**Applies to:** All Narrative OS deployments under a paid commercial agreement.

---

## Definitions

| Term | Definition |
|------|-----------|
| **Pipeline uptime** | The ingestion pipeline is running and processing events without sustained failure (> 15 min outage) |
| **API uptime** | `GET /api/v1/health` returns HTTP 200 |
| **Detection latency** | Time from a narrative first appearing in monitored sources to it being assigned an NTI score |
| **Alert delivery** | Webhook / email fires after a CRITICAL narrative is detected |
| **Business hours** | 09:00–18:00 in the customer's primary timezone, Monday–Friday |

---

## SLA Commitments

### 1. Availability

| Component | Monthly Uptime Target | Measurement Method |
|-----------|----------------------|-------------------|
| REST API (read operations) | 99.5% | `GET /api/v1/health` polled every 60s |
| Ingestion pipeline | 99.0% | Worker heartbeat age < 10 min |
| Dashboard | 99.0% | HTTP probe to `/:8501` |

**Scheduled maintenance:** Up to 4 hours per month, with 48-hour notice. Excluded from uptime calculation.

**Calculation:** `Uptime% = (total_minutes - downtime_minutes) / total_minutes × 100`

### Recovery Objectives

| Objective | Target | Notes |
|-----------|--------|-------|
| **RTO** (Recovery Time Objective) | 4 hours for P1 infrastructure incidents | Time to restore core API + pipeline service in a managed deployment |
| **RPO** (Recovery Point Objective) | 15 minutes for managed Postgres deployments; 24 hours for local SQLite-only setups without scheduled backups | Depends on backup cadence and deployment tier |

The RTO/RPO targets assume the customer follows the runbook in [RUNBOOK.md](../RUNBOOK.md), enables backups, and uses supported deployment topology.

---

### 2. Detection Latency

| Scenario | Target |
|----------|--------|
| CRITICAL narrative detected from first appearance | ≤ 15 minutes |
| HIGH narrative detected | ≤ 30 minutes |
| Full collection cycle (all sources) | ≤ 60 minutes |

This requires at least one relevant source to be in the monitored collection set.

---

### 3. Alert Delivery

| Alert Type | Target |
|------------|--------|
| CRITICAL narrative → webhook fires | ≤ 5 minutes after detection |
| CRITICAL narrative → email fires | ≤ 5 minutes after detection |
| WARNING narrative → log entry written | ≤ 1 minute |

---

### 4. Response Times (API)

| Endpoint Type | p95 Target | p99 Target |
|---------------|-----------|-----------|
| Health check | 100ms | 200ms |
| Narrative list / search | 500ms | 1,000ms |
| Analyst brief generation (LLM) | 10,000ms | 20,000ms |
| Counter-narrative generation (LLM) | 15,000ms | 30,000ms |

LLM-dependent endpoints are subject to third-party API availability (OpenRouter).

---

### 5. Data Retention

| Data Type | Retention Period |
|-----------|-----------------|
| Narrative events (raw) | 90 days |
| Narrative clusters and scores | 365 days |
| Analyst briefs | 365 days |
| Audit log (auth + actions) | 365 days |
| Deployment records | 365 days |
| Counter-narrative content | 365 days |

---

### 6. Support Response Times

| Severity | Definition | Response Time | Resolution Target |
|----------|-----------|---------------|------------------|
| P1 — Critical | Pipeline down > 15 min; no data flowing | 2 hours | 8 hours |
| P2 — High | Significant degradation; core features impaired | 8 hours (business) | 2 business days |
| P3 — Medium | Minor degradation; workaround available | 1 business day | 1 week |
| P4 — Low | Feature request; documentation; cosmetic | 3 business days | Roadmap |

---

## SLA Credits

If Narrative OS fails to meet a committed SLA in a given month:

| Availability Achieved | Credit Applied to Next Invoice |
|----------------------|-------------------------------|
| 99.0%–99.5% (API) | 10% |
| 98.0%–99.0% | 25% |
| < 98.0% | 50% |

Credits are applied to the following month's invoice. Credits are not redeemable for cash.

---

## Exclusions

The SLA does not apply when downtime is caused by:
- Third-party API failures (Twitter API, OpenRouter, Reddit, YouTube, etc.)
- Customer-provided infrastructure (VMs, network, credentials)
- Force majeure events
- Scheduled maintenance with 48-hour notice
- Customer's own configuration errors

---

## Measuring SLA Compliance

Run the SLA compliance report:
```bash
python scripts/sla_report.py                   # last 30 days
python scripts/sla_report.py --days 7          # last 7 days
python scripts/sla_report.py --output report.json
```

The report reads from:
- `collector_runs` table — pipeline run history
- `worker_state` table — heartbeat data
- `audit_log` table — system events

---

*To report an SLA breach: create an incident ticket with the timestamp range, affected component, and observed vs. committed metric.*
