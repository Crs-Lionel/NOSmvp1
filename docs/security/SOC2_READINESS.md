# SOC 2 Type I Readiness Checklist

**Organization:** Narrative OS
**Prepared:** 2026-03-19
**Target audit window:** 2026-Q3
**Auditor:** TBD
**Standard:** AICPA SOC 2 Trust Services Criteria (2017)

---

## Legend

| Symbol | Meaning |
|--------|---------|
| ✅ | Implemented and evidenced |
| 🔄 | In progress / partially implemented |
| ❌ | Not yet implemented |
| N/A | Not applicable to this system |

---

## CC1 — Control Environment

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC1.1 | COSO Principle 1: Commitment to integrity and ethical values | ✅ | Code of conduct in EMPLOYMENT.md; API auth enforced on all endpoints |
| CC1.2 | Board oversight of internal controls | 🔄 | Engineering lead acts as control owner; formal governance doc TBD |
| CC1.3 | Organizational structure and reporting lines | ✅ | RUNBOOK.md documents escalation path; docs/INCIDENT_RESPONSE.md P1–P4 chains |
| CC1.4 | Commitment to competence | ✅ | Mandatory code review via branch protection; PR templates enforced |
| CC1.5 | Accountability for internal control responsibilities | ✅ | Role-based API keys (admin/operator/viewer) in tenant_api_keys table |

---

## CC2 — Communication and Information

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC2.1 | COSO Principle 13: Uses relevant quality information | ✅ | Prometheus + Grafana dashboards; SLA reports auto-generated |
| CC2.2 | Communicates internally about control responsibilities | ✅ | RUNBOOK.md, INCIDENT_RESPONSE.md, ANALYST_GUIDE.md |
| CC2.3 | Communicates externally about service commitments | ✅ | docs/SLA.md with defined uptime and latency commitments |

---

## CC3 — Risk Assessment

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC3.1 | Specifies suitable objectives | ✅ | SLA objectives defined; CRITICAL narrative SLA ≤ 15 min |
| CC3.2 | Identifies and analyses risk | 🔄 | Threat model in this document (Section 8); formal risk register TBD |
| CC3.3 | Assesses fraud risk | 🔄 | Dead letter queue captures anomalous events; formal fraud control TBD |
| CC3.4 | Identifies and assesses significant changes | ✅ | Migration runner tracks all schema changes with version numbers |

---

## CC4 — Monitoring Activities

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC4.1 | Selects, develops, and performs ongoing evaluations | ✅ | Prometheus scrapes every 30s; alerting.py fires on CRITICAL events |
| CC4.2 | Evaluates and communicates deficiencies | ✅ | Dead letter queue + Slack/email alerts on anomaly detection |

---

## CC5 — Control Activities

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC5.1 | Selects and develops control activities | ✅ | Input validation via Pydantic schemas; SQL parameterised queries throughout |
| CC5.2 | Selects and develops technology controls | ✅ | Rate limiting per API key; circuit breaker on LLM/embedding calls |
| CC5.3 | Deploys through policies and procedures | ✅ | Docker Compose reproducible deployments; .env.example documents all config |

---

## CC6 — Logical and Physical Access Controls

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC6.1 | Implements logical access security measures | ✅ | X-API-Key authentication on all API routes; keys hashed (SHA-256) at rest |
| CC6.2 | Prior to issuing credentials, registers and authorizes users | ✅ | API key issuance via POST /api/v1/admin/keys with admin key required |
| CC6.3 | Removes access when no longer required | ✅ | `revoked` flag + `expires_at` in tenant_api_keys; immediate effect |
| CC6.4 | Prevents unauthorized access (network layer) | 🔄 | Docker network isolation; TLS recommended via reverse proxy (docs/DEPLOYMENT.md) |
| CC6.5 | Identifies and authenticates users before granting access | ✅ | All API endpoints require valid API key; 401 on missing/invalid key |
| CC6.6 | Restricts access based on least privilege | ✅ | Role enum: admin/operator/viewer; middleware enforces per-role access |
| CC6.7 | Protects against unauthorized access from outside boundaries | 🔄 | TLS termination at proxy layer; WAF recommended for production |
| CC6.8 | Manages changes to infrastructure configurations | ✅ | All infra changes via docker-compose.yml version-controlled in git |

### CC6 Outstanding Actions

- [ ] **MFA/TOTP for dashboard** — `app/services/totp_auth.py` enforces time-based OTP for Streamlit login (implemented in this release — see Section 9)
- [ ] **TLS enforcement** — Nginx/Caddy reverse proxy config with auto-TLS (Let's Encrypt) to be added to `docker-compose.yml`
- [ ] **IP allowlist** — Add optional `ALLOWED_IPS` env var to middleware

---

## CC7 — System Operations

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC7.1 | Detects and monitors for new vulnerabilities | ✅ | `scripts/security_audit.py` plus scheduled GitHub Actions dependency audit |
| CC7.2 | Monitors system components for anomalies | ✅ | Worker health checks via worker_state table; Prometheus alerts |
| CC7.3 | Evaluates security events to determine response | ✅ | CRITICAL narrative detection triggers automated alert within 5 min |
| CC7.4 | Responds to security incidents | ✅ | docs/INCIDENT_RESPONSE.md P1–P4 playbooks with escalation chains |
| CC7.5 | Identifies and develops remediation for identified vulnerabilities | ✅ | CI and scheduled audit workflows surface dependency and repository findings for remediation |

### CC7 Outstanding Actions

- [x] **Automated pip-audit in CI** — `pip-audit` now runs in CI
- [x] **Scheduled security scans** — Weekly GitHub Actions security audit workflow added

---

## CC8 — Change Management

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| CC8.1 | Authorizes, designs, develops, and implements changes | ✅ | All changes via PR; migration runner enforces ordered schema versioning |
| CC8.1a | Uses a defined SDLC | ✅ | Branch protection (main); CI tests gate merges |
| CC8.1b | Approves changes before implementation | ✅ | PR review required; approval_queue for AI-generated response deployment |
| CC8.1c | Tests changes before implementation | ✅ | pytest suite; `--cov-fail-under=50` threshold enforced |
| CC8.1d | Separates test and production environments | ✅ | `ENV=development` SQLite vs `ENV=production` Postgres |

---

## A1 — Availability

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| A1.1 | Maintains, monitors, and evaluates current processing capacity | ✅ | Load test script (`scripts/load_test.py`) validates p95 < 2000ms |
| A1.2 | Designs, develops, and implements environmental protections | ✅ | Docker health checks; automatic container restart on failure |
| A1.3 | Recovers from disasters | ✅ | Backup validation script (`scripts/validate_backup.py`); restore procedure in RUNBOOK.md |

### A1 Outstanding Actions

- [x] **Automated backup validation** — `scripts/validate_backup.py` restores to temp DB and verifies row counts for SQLite-backed environments; CI runs the validation lane
- [x] **RTO/RPO documentation** — Recovery Time Objective and Recovery Point Objective defined in SLA.md

---

## C1 — Confidentiality

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| C1.1 | Identifies and maintains confidential information | ✅ | Tenant isolation via tenant_id on all core tables (migration 0022) |
| C1.2 | Disposes of confidential information | 🔄 | Data retention worker (implemented in this release — see Section 11); purge audit log |

### C1 Outstanding Actions

- [ ] **Encryption at rest** — Document Postgres `pgcrypto` or filesystem-level encryption requirement
- [ ] **Data classification policy** — Label PII fields (author, url) in schema; apply field-level access controls

---

## P1–P8 — Privacy (Partial Coverage)

| # | Criteria | Status | Evidence / Notes |
|---|----------|--------|-----------------|
| P1.1 | Privacy notice communicated to data subjects | 🔄 | Public-facing privacy policy TBD |
| P3.1 | Personal data collected only for stated purposes | ✅ | Only public content metadata collected; no private account data |
| P4.2 | Disposes of personal data per retention schedule | 🔄 | Retention worker enforces DATA_RETENTION_DAYS (default 90 days) |

---

## Section 8 — Threat Model

### Assets

| Asset | Classification | Controls |
|-------|---------------|----------|
| Narrative event database | Confidential | Tenant isolation, parameterised SQL, backups |
| LLM API keys | Secret | `.env` excluded from git; secrets provider interface |
| Counter-narrative content | Internal | Approval queue before deployment |
| API keys (tenant) | Secret | SHA-256 hashed; never logged in plaintext |
| Analyst briefs (PDF) | Confidential | Auth required; per-tenant access control |

### Threat Scenarios

| Threat | Likelihood | Impact | Mitigation |
|--------|-----------|--------|-----------|
| API key compromise | Medium | High | Key revocation endpoint; short TTL keys |
| Prompt injection via collected content | Medium | High | Content sanitised before LLM prompts; no tool-calling on untrusted input |
| Tenant data leakage | Low | Critical | tenant_id enforced at query layer; unit tests for cross-tenant queries |
| LLM API key exfiltration | Low | High | Key in env only; never written to DB or logs |
| Denial of service (API) | Medium | Medium | Rate limiting per API key; circuit breaker |
| Supply chain attack (pip deps) | Low | High | pip-audit in CI; pinned deps in requirements.txt |
| Insider threat | Low | High | Audit log for all approval actions; separation of AI generation vs. human approval |

---

## Section 9 — MFA / TOTP Implementation

Dashboard login is protected by time-based one-time passwords (TOTP) when `DASHBOARD_TOTP_SECRET` is set in the environment.

**Implementation:** `app/services/totp_auth.py`

- Uses `pyotp` library (RFC 6238 compliant)
- 30-second token window with ±1 step tolerance
- Secret stored as env var (never in DB)
- Streamlit session state tracks authentication per browser session
- Falls back to password-only when `DASHBOARD_TOTP_SECRET` is not set

**Setup:**
```bash
# Generate a TOTP secret
python -c "import pyotp; print(pyotp.random_base32())"
# Add to .env
DASHBOARD_TOTP_SECRET=<generated_secret>
# Scan the QR code with Google Authenticator / Authy
python -m app.services.totp_auth --show-qr
```

---

## Section 10 — Automated Backup Validation

**Implementation:** `scripts/validate_backup.py`

Runs nightly (or on-demand). Procedure:
1. Dumps production DB to timestamped `.sql.gz`
2. Restores to an isolated temp DB
3. Verifies row counts on 5 core tables
4. Writes pass/fail to `logs/backup_validation.jsonl`
5. Fires alert webhook on validation failure

---

## Section 11 — Data Retention Enforcement

**Implementation:** `app/workers/retention_worker.py`

- Configurable via `DATA_RETENTION_DAYS` (default 90) and `AUDIT_RETENTION_DAYS` (default 365)
- Runs daily at 02:00 UTC
- Purges `narrative_events`, `generated_responses`, `response_deployments` older than threshold
- Writes purge summary to `data_retention_audit` table for compliance evidence
- Never purges `audit_log` within retention window

---

## Section 12 — Evidence Collection Checklist (for Auditor)

| Evidence Item | Location | Frequency |
|--------------|----------|-----------|
| API access logs | `logs/api_access.jsonl` | Continuous |
| Alert history | `logs/alerts.jsonl` | On event |
| SLA compliance report | `logs/sla_report.json` | Weekly (scripts/sla_report.py) |
| Security audit results | `logs/security_audit.json` | Weekly (scripts/security_audit.py) |
| Backup validation results | `logs/backup_validation.jsonl` | Nightly |
| Data retention audit | DB table `data_retention_audit` | Daily |
| Load test results | `logs/load_test_report.json` | Per deploy |
| LLM cost benchmark | `logs/llm_cost_benchmark.json` | Monthly |
| Migration version history | DB table `schema_migrations` | Per deploy |
| Approval audit trail | DB table `approval_audit` | Continuous |

---

*This document is maintained by the Engineering Lead. Review and update quarterly or after any significant infrastructure change.*
