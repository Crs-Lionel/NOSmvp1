# Narrative OS — Commercial MVP Execution Plan

> **Mission:** Bridge the gap from Technical MVP → VC-Fundable Commercial Product.
> The system proves the thesis. This plan makes it investable.

**Starting point:** Technical MVP (pipeline works end-to-end, single git commit, zero production history)
**Target:** Commercial MVP ready for a paying pilot customer and credible investor conversations

**Status (2026-03-22):** All five engineering phases complete. Phase 7 (Deployment Architecture + Governance) also complete — multi-modal deployment (SaaS/VPC/on-prem/air-gap/edge), control plane (node identity, fleet registry, upgrade lifecycle, signed heartbeats), policy runtime (OPA+Python, semver versioning, hash-chained audit), and federation governance (trust tiers, cert handshake, conflict resolution) all CA-accepted. Outstanding: pilot customer, multi-tenant query enforcement in application layer, async pipeline redesign, NTI calibration (needs ~200 scored narratives).

---

## How to Read This Plan

Each phase has:
- **Goal** — the one thing that must be true when the phase ends
- **Tasks** — concrete engineering work with specific files and definitions of done
- **Exit Criteria** — what "done" means before moving to the next phase

Phases are sequential. Do not start Phase 2 until Phase 1 exit criteria are met.

---

## Phase 1 — Production Hardening (Weeks 1–2)
**Goal: The system runs for 72 hours without crashing. Every failure is detected and logged.**

This is the foundation. Nothing else matters if the pipeline can't sustain itself.

### 1.1 — Load Testing Setup

**Why:** "Scales to 1,000 narratives/day" is a claim. Without a load test, it's fiction.

**Tasks:**
- Install `locust` as a dev dependency in `requirements.txt`
- Create `scripts/load_test.py`:
  - Simulate 100 concurrent event ingestion requests to `POST /api/v1/events` (or pipeline ingestion)
  - Ramp from 10 → 100 → 500 narratives/day equivalent
  - Measure: p50/p95/p99 response time, error rate, DB connection saturation
  - Output: `logs/load_test_report.json` with timestamp, concurrency, throughput, error %
- Create `scripts/load_test.ps1` wrapper for Windows
- Target: sustain 500 narratives/day with p95 < 2s, error rate < 1%

**Definition of done:** `python scripts/load_test.py --duration 600 --users 50` completes and writes a passing report.

---

### 1.2 — LLM Cost Benchmarking

**Why:** Unit economics are foundational to pricing and investor credibility.

**Tasks:**
- Create `scripts/benchmark_llm_cost.py`:
  - Run 10 counter-narrative generations via `app/response/content_generator.py`
  - Run 10 NTI analysis passes via `app/intelligence/narrative_detector.py`
  - Run 10 analyst brief generations via `app/intelligence/analyst_brief.py`
  - Record: tokens_in, tokens_out, latency, estimated cost (at OpenRouter pricing)
  - Output: `logs/llm_cost_benchmark.json`
- Add `cost_per_narrative_usd` field to `roi_snapshots` table (migration 0022)
- Wire actual cost tracking into `app/services/llm_service.py` — log `usage.total_tokens` on each call
- Target numbers to establish: cost per narrative detection, cost per brief, cost per counter-narrative set (all 7 formats)

**Definition of done:** Run the script. Have a documented cost-per-narrative number in `logs/llm_cost_benchmark.json`.

---

### 1.3 — Test Coverage Report

**Why:** Investors with technical diligence will run `pytest --cov`. Be ready.

**Tasks:**
- Add `pytest-cov` to `requirements.txt` (already likely present, confirm)
- Update `pytest.ini`:
  - Raise `--cov-fail-under` from 30 to 50 (target: 60 by Phase 2)
  - Add `--cov-report=html:htmlcov` for HTML report generation
  - Add `--cov=app` to cover the full `app/` package
- Run `pytest --cov=app --cov-report=html --cov-report=term-missing`
- Fix any test failures blocking coverage run
- Generate `htmlcov/` directory — this is the artifact for investor due diligence
- Target: ≥50% line coverage on `app/`

**Definition of done:** `pytest --cov=app` exits 0 with coverage ≥ 50% printed to terminal.

---

### 1.4 — Wire Prometheus to Grafana

**Why:** "Monitoring is in place" must be demonstrable, not just claimed.

**Tasks:**
- `app/services/monitoring.py` already outputs Prometheus format via `render_prometheus_metrics()` — verify the `/api/v1/metrics` endpoint serves this correctly
- Add `grafana` service to `docker-compose.yml`:
  ```yaml
  grafana:
    image: grafana/grafana:10-alpine
    ports: ["3000:3000"]
    volumes:
      - grafana_data:/var/lib/grafana
      - ./monitoring/grafana/dashboards:/etc/grafana/provisioning/dashboards
      - ./monitoring/grafana/datasources:/etc/grafana/provisioning/datasources
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=${GRAFANA_PASSWORD:-admin}
  ```
- Add `prometheus` service to `docker-compose.yml` with scrape config targeting the API `/metrics` endpoint
- Create `monitoring/grafana/dashboards/narrative_os.json` — dashboard with panels:
  - Events ingested per hour
  - NTI tier distribution (CRITICAL / HIGH / MEDIUM / LOW)
  - Dead letter queue depth
  - Worker health (up/down)
  - Pipeline run success/failure rate
  - CIB flagged events count
- Create `monitoring/grafana/datasources/prometheus.yaml`

**Definition of done:** `docker compose up` starts Grafana. Navigate to `localhost:3000`. NTI tier distribution panel shows live data.

---

### 1.5 — Slack / Webhook Alerting End-to-End Test

**Why:** Alerting exists in code (`alerting.py`) but has never been fired in production.

**Tasks:**
- `app/services/alerting.py` already has `_fire_webhook()` — verify it works against a real Slack incoming webhook URL
- Add `ALERT_WEBHOOK_URL` to `.env.example` with instructions
- Add `ALERT_TEST_MODE=true` setting that fires a test alert on startup (INFO level, clearly marked as test)
- Enhance `scripts/publish_alerts.py` to:
  - Accept `--dry-run` flag (print payload without sending)
  - Accept `--force-fire` flag (send even if no CRITICAL alerts)
- Test against a real Slack workspace or a webhook.site URL
- Document the webhook setup in `DEPLOYMENT.md`

**Definition of done:** `python scripts/publish_alerts.py --force-fire` sends a Slack-format webhook that appears in a configured channel.

---

### Phase 1 Exit Criteria

| Criterion | Measurement |
|-----------|-------------|
| Load test passing | `scripts/load_test.py` report: error rate < 1%, p95 < 2s |
| Cost per narrative documented | `logs/llm_cost_benchmark.json` exists with real numbers |
| Test coverage ≥ 50% | `pytest --cov=app` output |
| Grafana dashboard live | `localhost:3000` shows NTI tier chart with data |
| Alert fires to Slack | Slack message visible in test channel |

---

## Phase 2 — Operational Credibility (Weeks 3–4)
**Goal: A non-engineer can operate this system. Every production scenario has a documented response.**

### 2.1 — Deployment Runbook (Full Version)

**Why:** `DEPLOYMENT.md` is a start but is incomplete for production operations.

**Tasks:**
- Expand `DEPLOYMENT.md` into a full `RUNBOOK.md` with sections:
  - **System Architecture Diagram** (ASCII or Mermaid): collector → pipeline → storage → API → dashboard
  - **Startup sequence:** exact order, health check commands, expected output
  - **Common failure modes and fixes:**
    - `Worker crash: ingestion_pipeline` → how to detect, how to restart, how to drain dead letters
    - `Database connection pool exhausted` → symptoms, fix, prevention
    - `LLM API rate limit hit` → circuit breaker behavior, fallback
    - `Embedding service failure` → hash fallback, how to re-embed after fix
    - `Dead letter queue growing` → investigation commands, reprocessing
  - **Scaling checklist:** what to do when processing > 1,000 events/day
  - **Backup and restore:** Postgres dump command, restore command, test restore procedure
  - **Log locations:** `logs/`, structured JSONL format, how to grep
  - **Key metrics to watch:** dead_letter_count, nti_critical_count, worker_heartbeat_age

**Definition of done:** A new engineer (not the author) can follow RUNBOOK.md to deploy, operate, and recover from each documented failure mode without asking for help.

---

### 2.2 — SLA Document

**Why:** Required before any paid contract can be signed.

**Tasks:**
- Create `docs/SLA.md`:
  - **Uptime commitment:** 99.5% monthly (pipeline), 99.9% (read API)
  - **Detection latency SLA:** CRITICAL narratives detected within 15 minutes of first appearance
  - **Alert delivery SLA:** Webhook fires within 5 minutes of CRITICAL detection
  - **Support response SLA:** critical issues within 2h, non-critical within 24h
  - **Data retention SLA:** events retained for 90 days, audit log retained for 365 days
  - **Measurement methodology:** how each SLA is tracked (health_check.py, Prometheus alerts)
  - **Credits:** what happens when SLAs are missed
- Create `scripts/sla_report.py`:
  - Reads run history and dead letter counts from DB
  - Computes uptime % for the last 30 days
  - Outputs `logs/sla_report.json`

**Definition of done:** `python scripts/sla_report.py` outputs an SLA compliance report.

---

### 2.3 — Incident Response Playbook

**Why:** Government and enterprise customers will ask "what happens when this breaks?"

**Tasks:**
- Create `docs/INCIDENT_RESPONSE.md`:
  - **Severity definitions:** P1 (pipeline down > 15min), P2 (high error rate), P3 (degraded), P4 (warning)
  - **On-call contacts:** template (fill in before customer goes live)
  - **Communication template:** internal, customer-facing
  - **P1 Response Checklist:**
    1. Check `GET /api/v1/health` — identify failing component
    2. Check `logs/` for last error
    3. Check worker state: `GET /api/v1/workers`
    4. Check dead letter queue depth: `GET /api/v1/dead-letters`
    5. Restart failing worker: `POST /api/v1/worker/release`
    6. If DB issue: check Postgres container health, run `scripts/postgres_smoke_test.py`
    7. Notify customer if downtime > 15 minutes
    8. Post-incident review within 24h
  - **Runbook links:** cross-reference RUNBOOK.md sections
  - **Post-incident template:** what happened, timeline, root cause, fix, prevention

**Definition of done:** Document exists. One team member reviews it and confirms all steps are executable.

---

### 2.4 — Real-Time Email Alerts

**Why:** Slack webhook requires a Slack workspace. Email is universal and customer-controlled.

**Tasks:**
- Add to `app/services/alerting.py`:
  - `_fire_email_alert(subject, body_html, to_addresses)` using SMTP (via `smtplib` or `aiosmtplib`)
  - Reads `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO` from settings
  - Called alongside `_fire_webhook()` when CRITICAL alert fires
- Add email fields to `app/config/settings.py`:
  - `smtp_host`, `smtp_port`, `smtp_user`, `smtp_password`, `alert_email_to`
- Update `.env.example` with SMTP configuration block
- Test with a Gmail app password or SendGrid SMTP relay

**Definition of done:** CRITICAL narrative detection triggers an email to `ALERT_EMAIL_TO` within 5 minutes.

---

### 2.5 — OpenTelemetry → Jaeger End-to-End

**Why:** `app/services/tracing.py` has OTel wired. Nobody has ever seen a trace. Make it visible.

**Tasks:**
- Add `jaeger` service to `docker-compose.yml`:
  ```yaml
  jaeger:
    image: jaegertracing/all-in-one:1.54
    ports:
      - "16686:16686"  # Jaeger UI
      - "4318:4318"    # OTLP HTTP receiver
  ```
- Set `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318` in docker-compose environment
- Verify `start_trace()` and `trace_span()` calls are present in:
  - `app/pipeline/ingestion_pipeline.py` — add if missing
  - `app/pipeline/narrative_pipeline.py` — add if missing
  - `app/intelligence/narrative_detector.py` — add if missing
- Navigate to `localhost:16686` after a pipeline run — confirm traces are visible

**Definition of done:** A full pipeline run (collect → detect → score → store) appears as a trace in Jaeger UI.

---

### Phase 2 Exit Criteria

| Criterion | Measurement |
|-----------|-------------|
| RUNBOOK.md written and reviewed | At least one person who didn't write it can follow it |
| SLA document exists | `docs/SLA.md` committed, `sla_report.py` runs cleanly |
| Incident playbook exists | `docs/INCIDENT_RESPONSE.md` committed |
| Email alerts working | Test CRITICAL narrative fires email |
| Traces visible in Jaeger | Jaeger UI at `localhost:16686` shows pipeline spans |

---

## Phase 3 — Customer-Facing Layer (Weeks 5–8)
**Goal: A customer's analyst can onboard themselves without engineering support.**

### 3.1 — Analyst Onboarding Guide

**Why:** The first customer will need this on day one. It must exist before the pilot starts.

**Tasks:**
- Create `docs/ANALYST_GUIDE.md`:
  - **What is Narrative OS?** — one-page explainer written for a communications professional, not an engineer
  - **Logging in:** Dashboard URL, API key setup, what each role can do
  - **Reading the dashboard:**
    - Top-5 threats panel: what each column means, when to act
    - NTI score interpretation: what 75+ means, what to do about it
    - Actor registry: how to read risk tiers, what CIB-linked means
    - Narrative lifecycle: when PEAK is more dangerous than EMERGING
    - Approval queue: how to review generated content, what "Request Edit" does
    - Deployment status: what "Ready" vs "Offline" means per channel
  - **Responding to a CRITICAL narrative:** step-by-step workflow with screenshots
  - **Approving and deploying counter-narrative content:** illustrated workflow
  - **Interpreting ROI metrics:** what effectiveness rate means, how to read trajectory
  - **FAQ:** common analyst questions

**Definition of done:** A communications professional with no engineering background reads the guide and correctly identifies and deploys a counter-narrative in a demo environment.

---

### 3.2 — External API Documentation

**Why:** Customers who integrate programmatically need documentation that doesn't require reading source code.

**Tasks:**
- FastAPI already generates OpenAPI at `/openapi.json` — but the descriptions are minimal
- Update `app/api/main.py`:
  - Add `summary` and `description` parameters to every `@router.get/post` decorator for all 50+ endpoints
  - Add request/response `example` values to all Pydantic schemas used in the API
  - Group endpoints with `tags=["Narratives"]`, `tags=["Actors"]`, `tags=["Deployment"]`, etc.
- Create `docs/API_QUICKSTART.md`:
  - Authentication (API key setup, header format)
  - 5 most common API flows with curl examples:
    1. List active CRITICAL narratives
    2. Get analyst brief for a narrative
    3. Approve a counter-narrative in the queue
    4. Deploy approved content to Twitter
    5. Get ROI metrics for the last 30 days
  - Rate limits table
  - Error codes reference
- Verify Swagger UI at `/docs` is fully usable with examples

**Definition of done:** A developer can make their first successful API call within 10 minutes of reading `API_QUICKSTART.md`, without looking at source code.

---

### 3.3 — Self-Service Configuration Wizard

**Why:** Currently "requires engineering to configure and run." Eliminate this barrier.

**Tasks:**
- Create `scripts/setup_wizard.py` — interactive CLI wizard:
  - Prompts for required API keys (NewsAPI, Twitter, Reddit, etc.) with descriptions of what each enables
  - Validates each key with a test call before saving
  - Writes a valid `.env` file with all entered values
  - Asks which channels to enable (Twitter / Telegram / WhatsApp) and validates credentials
  - Runs health check at the end and prints a summary of what's enabled vs. disabled
  - Non-interactive mode: `--env-file path/to/.env` to validate an existing file
- Create `scripts/setup_wizard.ps1` wrapper
- Update `DEPLOYMENT.md` to point to the wizard as the recommended first step

**Definition of done:** A new user runs `python scripts/setup_wizard.py`, answers prompts, and the pipeline starts collecting data without any additional configuration steps.

---

### 3.4 — PDF Analyst Brief Export

**Why:** Government clients expect a physical document. "Print to PDF from the dashboard" is not acceptable.

**Tasks:**
- Add `weasyprint` or `reportlab` to `requirements.txt`
- Create `app/intelligence/brief_exporter.py`:
  - `export_brief_pdf(narrative_id, output_path)` — generates professional PDF
  - Layout: cover page (narrative title, threat tier, date), executive summary, NTI score breakdown (bar chart), actor table, timeline, recommended actions, appendix (raw signal data)
  - Use CSS-styled HTML → WeasyPrint for PDF generation (easier to maintain than programmatic PDF)
  - Include Narrative OS logo placeholder and client name field
- Create `app/templates/brief_template.html` — Jinja2 template for the brief
- Add API endpoint: `GET /api/v1/narratives/{id}/brief/pdf` — streams the PDF file
- Add "Export PDF" button to the dashboard narrative detail view
- Test: output a brief PDF for a real narrative and verify it looks professional

**Definition of done:** `GET /api/v1/narratives/{id}/brief/pdf` returns a downloadable PDF that looks like a professional intelligence report, not a developer printout.

---

### 3.5 — Actor Network Graph (Visual)

**Why:** Visual intelligence is the signature of Palantir-grade tools. "Who amplifies whom" is the question every analyst asks.

**Tasks:**
- `app/intelligence/narrative_actor_graph.py` exists — audit what it currently builds
- Extend with:
  - `build_actor_network(narrative_ids=None, top_n_actors=50)` — builds a directed graph where edges represent "Actor A posted in same narrative cluster as Actor B within 1 hour"
  - Edge weight = co-occurrence count
  - Node attributes: actor name, risk tier, CIB-linked flag, narrative count
- Add API endpoint: `GET /api/v1/actors/network` — returns graph as D3-compatible JSON `{nodes: [...], links: [...]}`
- In `dashboard.py`:
  - Replace or enhance existing Plotly network chart in the Actor Registry section
  - Use `networkx` + `plotly.graph_objects.Scatter` for force-directed layout
  - Node color = risk tier (red/orange/yellow/green)
  - Node size = narrative_count
  - Hover shows: actor name, tier, narrative count, CIB flag
  - Click on node: filter narrative list to that actor's narratives

**Definition of done:** Dashboard actor network graph renders with at least 10 nodes from real data, color-coded by risk tier, with hover details.

---

### Phase 3 Exit Criteria

| Criterion | Measurement |
|-----------|-------------|
| Analyst guide complete | Non-technical person can complete demo workflow unassisted |
| API docs complete | `/docs` fully usable; `API_QUICKSTART.md` produces first call in < 10 min |
| Setup wizard working | New user can go from zero to running pipeline via wizard only |
| PDF brief exports | `GET .../brief/pdf` returns professional-looking PDF |
| Actor network graph live | Dashboard shows force-directed graph with risk-colored nodes |

---

## Phase 4 — Differentiator Features (Weeks 9–16)
**Goal: Build capabilities that no competitor has. Make the "Palantir identifies, we identify + deploy + measure" claim visually undeniable.**

### 4.1 — Image Generation Integration

**Why:** The dashboard says "image_prompt format" is stored — but no image is ever generated. Complete this.

**Tasks:**
- `app/response/content_generator.py` already generates DALL-E prompts in `image_prompt` format — confirm this
- Add `app/services/image_service.py`:
  - `generate_image(prompt, style="photorealistic")` → `ImageResult(url, b64, revised_prompt, model, cost_usd)`
  - Primary: OpenAI DALL-E 3 via API
  - Fallback: Stability AI / Stable Diffusion API
  - Store result URL in `content_formats` table
- Add API endpoint: `POST /api/v1/responses/{id}/generate-image` — triggers image generation for an approved text response
- Dashboard: in Approval Queue panel, show generated image thumbnail next to the text if `image_url` is populated
- Cost tracking: log image generation cost per call

**Definition of done:** Approve a counter-narrative → click "Generate Image" → image appears in dashboard within 30 seconds.

---

### 4.2 — Audio Generation Integration (ElevenLabs)

**Why:** Audio counter-narratives (podcast-style, press release audio) are a genuine capability gap in the market.

**Tasks:**
- `app/response/content_generator.py` already generates audio scripts — confirm `audio_script` format content
- Add `app/services/audio_service.py`:
  - `generate_audio(script_text, voice_id=None)` → `AudioResult(audio_url, duration_seconds, model, cost_usd)`
  - Primary: ElevenLabs TTS API
  - Fallback: OpenAI TTS (`tts-1-hd`) if ElevenLabs unavailable
  - Store audio URL/file path in `content_formats` table
- Add API endpoint: `POST /api/v1/responses/{id}/generate-audio`
- Dashboard: show audio player widget (Streamlit `st.audio()`) in Approval Queue for audio-format responses
- Add `ELEVENLABS_API_KEY` to `.env.example` and `settings.py`

**Definition of done:** Approve a counter-narrative audio script → click "Generate Audio" → `st.audio()` player appears in dashboard with playable audio.

---

### 4.3 — Narrative Mutation Detection

**Why:** Hostile narratives reframe when suppressed. "Vaccines cause autism" becomes "doctors hiding truth." Detecting mutation is a genuine analytical capability.

**Tasks:**
- Create `app/intelligence/narrative_mutation.py`:
  - `detect_mutations(narrative_id, lookback_hours=168)` → `List[MutationEvent]`
  - Algorithm:
    1. Pull all events for a narrative cluster in the lookback window
    2. Compute embedding centroids for 24h buckets
    3. If cosine distance between consecutive bucket centroids > 0.35, flag as mutation candidate
    4. Use LLM to describe the framing shift: "Original framing: X → New framing: Y"
  - `MutationEvent`: narrative_id, detected_at, similarity_score, original_framing, new_framing, event_count_before, event_count_after
- Add `narrative_mutations` table (migration 0022):
  - narrative_id, detected_at, similarity_score, original_framing, new_framing, analyst_verified (bool)
- Add API endpoint: `GET /api/v1/narratives/{id}/mutations`
- Dashboard: in the narrative detail / lifecycle section, show a "Mutation History" expander listing detected reframings

**Definition of done:** `detect_mutations(narrative_id)` returns at least one mutation event on a real narrative that has been active for > 72 hours.

---

### 4.4 — Mobile-Responsive Dashboard Upgrade

**Why:** Executive stakeholders read briefings on phones. Streamlit's default layout is desktop-only.

**Tasks:**
- Streamlit 1.30+ supports custom CSS injection via `st.markdown("<style>...</style>", unsafe_allow_html=True)`
- Add `app/assets/mobile.css`:
  - Responsive breakpoints for 768px and 480px widths
  - Stack columns vertically on mobile
  - Increase tap target sizes for buttons (Approve/Reject)
  - Reduce chart sizes on mobile (use simplified chart variants)
- Inject CSS at dashboard startup
- Key panels to optimize for mobile:
  - Top-5 Threats (card layout instead of table)
  - NTI score badges (large colored boxes)
  - Approval queue (full-width cards, big action buttons)
- Test at 375px viewport width (iPhone SE)

**Note:** If budget allows, evaluate replacing Streamlit with a React + FastAPI frontend post-Phase 4. Streamlit is a prototype tool; enterprise clients expect branded web applications. This is a post-Series A decision.

**Definition of done:** Dashboard at 375px viewport width is usable without horizontal scrolling. Key metrics are readable. Approve/Reject buttons are tappable.

---

### 4.5 — Multi-Language Support Foundation

**Why:** International government clients require local-language monitoring and counter-narrative generation.

**Tasks:**
- `app/pipeline/ingestion_pipeline.py` — add language detection on ingestion:
  - Use `langdetect` library (already in requirements or add it)
  - Store `language` field in `narrative_events.language` (column already exists — confirm)
- `app/intelligence/narrative_clustering.py` — add language-aware clustering:
  - Cluster events within the same detected language
  - Or use multilingual embeddings (`paraphrase-multilingual-mpnet-base-v2` from sentence-transformers)
- `app/response/content_generator.py` — add `target_language` parameter to all generation functions:
  - Pass `target_language` to LLM prompt: "Generate counter-narrative content in {language}"
  - Test with Spanish, French, Arabic
- Dashboard: add language filter to "Top 5 Threats" and narrative list panels
- API: add `?language=es` filter to `GET /api/v1/narratives`

**Definition of done:** Feed a Spanish-language news RSS feed. Confirm Spanish events are detected, clustered separately, and counter-narrative generated in Spanish.

---

### Phase 4 Exit Criteria

| Criterion | Measurement |
|-----------|-------------|
| Image generation | Dashboard shows generated counter-narrative image |
| Audio generation | Dashboard plays generated audio clip |
| Mutation detection | `GET /api/v1/narratives/{id}/mutations` returns data for active narrative |
| Mobile dashboard | 375px viewport usable without horizontal scroll |
| Multi-language | Spanish narrative detected, counter-narrative generated in Spanish |

---

## Phase 5 — Enterprise Readiness (Weeks 17–24)
**Goal: The system can be sold to and operated by an enterprise or government client.**

### 5.1 — Multi-Tenant Isolation

**Why:** Every enterprise customer requires their data to be invisible to other customers.

**This is a significant schema redesign. Plan carefully before executing.**

**Tasks:**
- Add `tenant_id UUID NOT NULL` column to all core tables:
  - `narrative_events`, `generated_narratives`, `generated_responses`, `actor_identities`, `actor_narrative_links`, `narrative_trajectory`, `response_deployments`, `approval_audit`, `collector_runs`, `dead_letter_events`, `audit_log`, `roi_snapshots`, `campaign_tracker`, `lifecycle_events`, `actor_risk_history`
  - Migration 0023: `ALTER TABLE x ADD COLUMN tenant_id UUID NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'`
  - The default UUID is the "default tenant" (existing data)
- Add `tenants` table: `tenant_id (PK), name, created_at, status, config_json`
- Add `api_keys` table linked to `tenant_id` (replace current single-key config)
- All repository functions must add `WHERE tenant_id = ?` to every query
- Create `app/services/tenant_context.py`:
  - `get_current_tenant_id()` — reads from request context (set by API key lookup)
  - `require_tenant()` — FastAPI dependency that sets tenant context from API key
- Row-level security: never query without tenant filter (enforce via linter check)
- Docker: each tenant gets a namespace, not necessarily a separate DB instance

**Definition of done:** Two tenants can operate simultaneously. Tenant A cannot see Tenant B's narratives, actors, or deployments via any API endpoint.

---

### 5.2 — SOC 2 Type I Preparation

**Why:** US government and enterprise mandated. Without this, procurement is blocked.

**SOC 2 Type I checks readiness at a point in time (Type II checks over 6 months).**

**Tasks:**
- Create `docs/SOC2_READINESS.md` tracking all Trust Service Criteria:
  - **CC6 — Logical Access Controls:**
    - [x] API key auth with HMAC comparison
    - [x] Role-based access (admin vs viewer)
    - [x] Audit log for all auth events
    - [ ] MFA for dashboard login — add TOTP support
    - [ ] Automatic session expiry — enforce `dashboard_session_ttl_minutes`
    - [ ] Access review process documented
  - **CC7 — System Operations:**
    - [x] Health monitoring (`/api/v1/health`)
    - [x] Alerting on CRITICAL events
    - [x] Dead letter queue for failed operations
    - [ ] Automated backup validation
    - [ ] Change management process documented
  - **CC8 — Change Management:**
    - [x] Git version control
    - [ ] PR review requirement (GitHub branch protection)
    - [ ] Staging environment separate from production
    - [ ] Deployment approval process documented
  - **A1 — Availability:**
    - [x] SLA document (from Phase 2)
    - [ ] Automated uptime monitoring (UptimeRobot or equivalent)
    - [ ] Disaster recovery procedure documented
  - **C1 — Confidentiality:**
    - [x] Secrets via environment variables only
    - [x] No credentials in logs (verify with log audit)
    - [ ] Data encryption at rest (Postgres encryption or volume encryption)
    - [ ] Data retention policy enforced (90-day purge for events)
- Implement each unchecked item above
- Engage a SOC 2 auditor for Type I assessment after all items are checked

**Definition of done:** All criteria in `SOC2_READINESS.md` are checked. Auditor engagement initiated.

---

### 5.3 — Data Retention Enforcement

**Why:** SOC 2 C1 requires it. GDPR requires it. Government clients require it.

**Tasks:**
- `app/storage/retention_repository.py` exists — audit what it implements
- Add `app/workers/retention_worker.py`:
  - Runs daily at midnight (via cron or pipeline scheduler)
  - Purges `narrative_events` older than `DATA_RETENTION_DAYS` (default: 90)
  - Purges `audit_log` older than `AUDIT_RETENTION_DAYS` (default: 365) — except for compliance holds
  - Purges `dead_letter_events` older than 30 days
  - Logs purge counts to `collector_runs` table
- Add `DATA_RETENTION_DAYS` and `AUDIT_RETENTION_DAYS` to `settings.py` and `.env.example`
- Add retention stats to `GET /api/v1/health` response

**Definition of done:** Retention worker runs daily. `GET /api/v1/health` shows next scheduled purge and last purge count.

---

### 5.4 — Redis Queue in Production

**Why:** The database-backed queue is a bottleneck at scale. Redis is already in `docker-compose.yml`.

**Tasks:**
- `app/services/queue_provider.py` exists — verify it has a Redis backend implementation
- `QUEUE_BACKEND=redis` is already a setting — test the full pipeline with Redis enabled
- Load test at 1,000 events/day with Redis queue vs. DB queue — measure throughput difference
- Update `DEPLOYMENT.md`: Redis queue is the recommended production configuration
- Add Redis health check to `GET /api/v1/health`

**Definition of done:** `docker compose up` with `QUEUE_BACKEND=redis` passes the load test (1,000 narratives/day, p95 < 2s, error rate < 1%).

---

### Phase 5 Exit Criteria

| Criterion | Measurement |
|-----------|-------------|
| Multi-tenant working | Two-tenant isolation test passing |
| SOC 2 readiness | All criteria in `SOC2_READINESS.md` checked |
| Data retention enforced | Retention worker runs daily, purge counts logged |
| Redis queue production-ready | Load test passes with `QUEUE_BACKEND=redis` |

---

## Parallel Track — Business Readiness (Ongoing from Week 1)

These tasks are non-engineering but must happen in parallel with the technical phases:

### B1 — Pilot Customer Acquisition (Weeks 1–8) ✅ LOI Received — March 2026

**Status:** Letter of Intent received from first pilot customer (March 2026). Pilot engagement in progress.

**Next steps:**
- Convert LOI to signed pilot contract
- Stand up dedicated pipeline instance for pilot customer
- Run 30-day live pilot: real data collection, narrative detection, brief generation, counter-narrative approval
- Capture metrics (MTTD, MTTR, NTI trajectory) for case study and investor evidence

### B2 — Pricing Model (Week 4)

**Recommended pricing structure for B2B intelligence SaaS:**

| Tier | Price | Includes |
|------|-------|----------|
| Starter | $5,000/month | 500 narratives/month monitored, 1 analyst seat, email alerts, text counter-content only |
| Professional | $15,000/month | 2,000 narratives/month, 3 analyst seats, all 7 content formats, Twitter + Telegram deployment, PDF briefs |
| Enterprise | $50,000+/month | Unlimited narratives, unlimited seats, multi-tenant, dedicated deployment, SLA, SOC 2 |

**Unit economics to establish (from Phase 1.2):**
- Cost to process 1 narrative end-to-end (LLM + storage + compute)
- At Starter pricing ($5,000/month ÷ 500 narratives = $10/narrative), what's the gross margin?
- Target: > 70% gross margin at Professional tier

### B3 — Investor Demo Environment (Week 8)

**Tasks:**
- Stand up a persistent demo environment (separate from development)
- Pre-populate with 30 days of real collected narrative data
- Create 5 "showcase narratives" that demonstrate CRITICAL detection → brief generation → approval → deployment → ROI measurement
- Record a 5-minute screen capture walkthrough
- Prepare a one-page "Technical Fact Sheet" (architecture diagram, data sources, capabilities, metrics achieved in pilot)

### B4 — Legal Review (Week 6)

**Non-negotiable before any customer signs:**
- Legal review of use case positioning: "defensive narrative intelligence" vs. "influence operations"
- Terms of Service template for customers
- Data processing agreement template (GDPR compliance)
- Review collector ToS compliance (Twitter API ToS, Reddit API ToS, etc.)
- Intellectual property: who owns the counter-narratives generated?

---

## Summary Timeline

| Week | Technical Phase | Business Track |
|------|----------------|----------------|
| 1–2 | Phase 1: Load test, cost benchmark, Grafana, alerts | Identify pilot customer targets |
| 3–4 | Phase 2: Runbook, SLA, incident playbook, email alerts, Jaeger | Pricing model, demo deck |
| 5–8 | Phase 3: Analyst guide, API docs, wizard, PDF export, actor graph | Run pilot customer, legal review |
| 9–16 | Phase 4: Image/audio gen, mutation detection, mobile, multi-language | Investor demo environment, case study |
| 17–24 | Phase 5: Multi-tenant, SOC 2, Redis, retention | Series A preparation |

---

## What Success Looks Like After Each Phase

| Phase | Investor Narrative |
|-------|-------------------|
| After Phase 1 | "The system is stable, monitored, and cost-efficient. We know our unit economics." |
| After Phase 2 | "We have operational documentation and SLAs. We can sign a contract." |
| After Phase 3 | "A customer can self-serve. We have a pilot running." |
| After Phase 4 | "No competitor generates counter-narratives in 7 formats + audio + image. We do." |
| After Phase 5 | "We can serve enterprise and government clients with data isolation and SOC 2." |

---

## The One Non-Negotiable

Every technical phase can be delayed. One thing cannot:

**Get a pilot customer running by Week 8.**

A signed LOI or a 30-day free pilot with a real organization is worth more than any feature in this plan. The technical work makes the pitch credible. The pilot makes the pitch real.

Without proof of demand, this is still a science project regardless of how many features are built.

---

*Plan version: 1.1*
*Date: 2026-03-19 | Last updated: 2026-03-22*
*Status: Phases 1–5 complete. Phase 7 (Deployment Architecture + Governance) CA-accepted 2026-03-22. Next: pilot customer acquisition (B1), multi-tenant enforcement, async pipeline.*
