# Narrative OS — Incident Response Playbook

**Version:** 1.0 | **Last updated:** 2026-03-19

---

## Severity Definitions

| Severity | Definition | Examples |
|----------|-----------|---------|
| **P1 — Critical** | Complete service outage. No data flowing. No API. | Pipeline down > 15 min, database unreachable, API returning 500 on all requests |
| **P2 — High** | Significant degradation. Core features impaired. | Dead letter queue > 50, all LLM calls failing, deployment engine offline |
| **P3 — Medium** | Minor degradation. Workaround available. | Single collector failing, one channel offline, elevated latency |
| **P4 — Low** | Non-urgent. No user impact. | Documentation issue, cosmetic bug, feature request |

**SLA response targets:**
- P1: Acknowledge within **2 hours**, resolve within **8 hours**
- P2: Acknowledge within **8 business hours**, resolve within **2 business days**
- P3: Acknowledge within **1 business day**, resolve within **1 week**

---

## On-Call Contacts

> **Fill in before first customer goes live.**

| Role | Name | Contact | Hours |
|------|------|---------|-------|
| Primary on-call | [Name] | [Phone / Slack] | 24/7 |
| Secondary on-call | [Name] | [Phone / Slack] | 24/7 |
| Engineering lead | [Name] | [Phone / Slack] | Business hours |
| Customer contact | [Name] | [Email / Phone] | Business hours |

---

## Communication Templates

### Internal (Slack / team channel)

```
INCIDENT: [P1/P2/P3] — [Brief description]
Time detected: [HH:MM UTC]
Affected: [Component]
Symptoms: [What users/system is seeing]
Investigating: [@engineer]
Status page: [Link if applicable]
```

### Customer-facing (email — for P1/P2 only)

```
Subject: Narrative OS — Service Notification [INCIDENT-YYYY-MM-DD-NN]

We are aware of an issue affecting [component] starting at approximately [HH:MM UTC].

Current status: Investigating / Mitigating / Resolved

Impact: [Description of what is affected and what is NOT affected]

Expected resolution: [Time estimate or "We will update you in 1 hour"]

We apologise for any disruption. We will send another update at [HH:MM UTC] or when resolved.

— Narrative OS Operations
```

---

## P1 Response Checklist

**Trigger:** API down OR pipeline not running for > 15 minutes OR customer reports complete service failure.

### Step 1 — Triage (5 minutes)

```bash
# 1. Check API health
curl http://localhost:8000/api/v1/health
# Expected: {"status": "ok"}

# 2. Check container status (if Docker)
docker compose ps

# 3. Check worker state
curl -H "X-API-Key: $API_ADMIN_KEY" http://localhost:8000/api/v1/workers

# 4. Check last pipeline run
curl -H "X-API-Key: $API_VIEWER_KEY" http://localhost:8000/api/v1/sources | python -m json.tool | head -40
```

**Decision tree:**
- API health returns non-200 → go to [API Down](#api-down-recovery)
- Worker heartbeat > 15 min old → go to [Worker Recovery](#worker-recovery)
- Database unreachable → go to [Database Recovery](#database-recovery)
- All healthy but no new events → check collectors (F1 in RUNBOOK.md)

---

### API Down Recovery

```bash
# Check logs
docker compose logs api --tail=50

# Restart API
docker compose restart api

# Wait 30 seconds then verify
sleep 30
curl http://localhost:8000/api/v1/health
```

If restart fails: check for port conflict (`lsof -i :8000`), disk full (`df -h`), or OOM kill (`dmesg | tail -20`).

---

### Worker Recovery

```bash
# Check worker logs
grep -i "error\|exception\|critical" logs/pipeline.log | tail -30

# Release stale worker lock
curl -X POST -H "X-API-Key: $API_ADMIN_KEY" http://localhost:8000/api/v1/worker/release

# Restart worker
docker compose restart worker

# Verify worker is heartbeating
sleep 60
curl -H "X-API-Key: $API_ADMIN_KEY" http://localhost:8000/api/v1/workers
# Look for recent heartbeat_at timestamp
```

---

### Database Recovery

```bash
# Check Postgres
docker compose logs postgres --tail=30
docker compose exec postgres pg_isready -U narrative -d narrative_os

# If Postgres is down
docker compose restart postgres
sleep 15
python scripts/postgres_smoke_test.py

# If data corruption suspected
docker compose stop
# Restore from latest backup (see [RUNBOOK.md](../RUNBOOK.md) — Backup and Restore)
```

---

### Step 2 — Notify (within 15 minutes of P1 declaration)

1. Post to internal incident channel using the **internal template** above
2. If customer is affected and downtime > 15 minutes: send customer-facing email
3. Assign an incident commander (usually the senior engineer on call)

---

### Step 3 — Mitigate

- Apply the recovery steps above
- Document every action taken with timestamps in the incident channel
- Keep customer updated every 30 minutes if unresolved

---

### Step 4 — Resolve and Close

1. Verify all health checks pass:
   ```bash
   python scripts/health_check.py
   curl http://localhost:8000/api/v1/health
   python scripts/postgres_smoke_test.py
   ```
2. Confirm data is flowing: check that `narrative_activity_stream_rows_total` is increasing in Grafana
3. Send resolution email to customer using template:
   ```
   Subject: Narrative OS — Incident Resolved [INCIDENT-YYYY-MM-DD-NN]

   The issue affecting [component] has been resolved at [HH:MM UTC].

   Root cause: [Brief description]
   Duration: [X hours Y minutes]

   We will share a full post-incident review within 24 hours.
   ```

---

### Step 5 — Post-Incident Review (within 24 hours)

Use the **Post-Incident Report Template** below.

---

## Post-Incident Report Template

```markdown
# Post-Incident Report — INCIDENT-YYYY-MM-DD-NN

**Date:** YYYY-MM-DD
**Severity:** P1 / P2 / P3
**Duration:** X hours Y minutes
**Services affected:** [List]
**Customers affected:** [Yes/No — how many]

## Timeline

| Time (UTC) | Event |
|------------|-------|
| HH:MM | Incident detected |
| HH:MM | On-call notified |
| HH:MM | Root cause identified |
| HH:MM | Mitigation applied |
| HH:MM | Service restored |
| HH:MM | Incident closed |

## Root Cause

[Describe what failed and why. Be technical and specific.]

## Impact

[What did users experience? What data was lost or delayed?]

## Resolution

[Exactly what was done to restore service.]

## Prevention

[What changes will prevent this from happening again?]

| Action | Owner | Target Date |
|--------|-------|-------------|
| [Action item] | [Name] | [Date] |

## Lessons Learned

[What did we learn? What did we do well? What could be improved?]
```

---

## Escalation Path

```
On-call engineer
        │
        │ (P1 unresolved after 1 hour)
        ▼
Engineering Lead
        │
        │ (P1 unresolved after 4 hours)
        ▼
CEO / Founder
        │
        │ (Customer contract at risk)
        ▼
Customer Success + Legal
```

---

## Runbook Cross-References

| Failure Mode | Runbook Section |
|--------------|----------------|
| Worker crash | RUNBOOK.md — F1 |
| DB pool exhausted | RUNBOOK.md — F2 |
| LLM rate limit | RUNBOOK.md — F3 |
| Embedding failure | RUNBOOK.md — F4 |
| Dead letter growing | RUNBOOK.md — F5 |
| Postgres down | RUNBOOK.md — F6 |
| Redis down | RUNBOOK.md — F7 |
| Channel deployment failure | RUNBOOK.md — F8 |

---

*For all incidents: maintain a written log in the incident channel. "If it isn't written down, it didn't happen."*
