# Narrative OS — Master Roadmap

> **Vision:** The world's most capable narrative intelligence and counter-narrative deployment platform.
> Build every system with the ambition to match and exceed Palantir's grade.

---

## What Narrative OS Does

Three pillars. One complete loop.

```
IDENTIFY  →  MANIPULATE  →  DEPLOY  →  MEASURE
```

| Pillar | Definition |
|---|---|
| **IDENTIFY** | Monitor the internet. Detect narratives targeting the client. Score their threat level in real time. |
| **MANIPULATE** | Understand the narrative — who is behind it, how fast it spreads, whether it is coordinated or organic, what actors drive it. |
| **DEPLOY** | Generate and publish counter-narrative content across every medium available in today's AI era: text, image, audio, video. |
| **MEASURE** | Track what worked. Close the loop. Feed outcomes back into scoring. |

**Target customers:** Countries, brands, and entities who need to detect, understand, and counter narratives working against them on the internet.

**The differentiator:** Anyone can build a monitoring dashboard. The ability to generate high-quality, multi-format counter-narrative content and deploy it at scale is what no one else has.

---

## Architecture Principles

Every piece of this system must be built to these standards:

1. **Ontology-first design** — The world model comes before the schema. Every entity, relationship, and behavior is typed.
2. **Observable by default** — Every module emits structured logs, metrics, and traces. If you can't measure it, you can't improve it.
3. **Fault-tolerant** — Circuit breakers, dead letter queues, retries with backoff. The system degrades gracefully, never crashes silently.
4. **Auditable** — Every action that affects a narrative, a score, or a deployment is recorded with a timestamp, actor, and reason. Immutable audit log.
5. **Modular** — Clear domain boundaries. Collectors don't know about scoring. Scoring doesn't know about deployment. Each layer is independently testable and replaceable.
6. **Human-in-the-loop** — No content is deployed without analyst approval. The system proposes; the human decides.
7. **Scalable architecture** — All design decisions must support horizontal scaling even if the first version runs on one machine.
8. **API-first** — Every capability is accessible via the REST API. The dashboard is a client of the API, not a special case.
9. **Security by default** — Auth on every endpoint. Secrets from environment only. No credentials in code or logs.
10. **Behavioral signals only** — All threat scoring uses internally observed, auditable signals. No dependency on external political ratings.

---

## Current State (Post-Phase 7 / 2026-03-22)

| Component | Status | Notes |
|---|---|---|
| Collection pipeline | ✅ ~95% | 25 collectors; rate-limited, circuit-broken, tested; GDELT ingests ont_events |
| Event processing (dedup, embed, clean) | ✅ ~90% | Worker threads with watchdog + dead letter queue |
| Narrative clustering + labeling | ✅ ~82% | HDBSCAN + LLM labeling; lifecycle, mutation, propagation; psychological_vectors + locations output |
| NTI scoring | ✅ ~98% | 7-signal behavioral composite + temporal decay + confidence intervals; versioned, calibratable |
| CIB detection | ✅ ~92% | Cosine similarity + temporal persistence + bot detection + cross-platform synchrony |
| Ontology graph (world model) | ✅ ~95% | 9 typed object types, 14 relationship types; semantic/hybrid search; schema v49; multi-tenant scoped |
| FastAPI REST API | ✅ ~92% | 80+ endpoints, auth, rate limiting, TOTP; control plane, policy, federation, audit groups |
| Streamlit dashboard | ✅ ~87% | 25 panels: M1–M4 + ontology search, action history, psychological vectors, location intelligence |
| Counter-narrative text generation | ✅ ~95% | 7 formats including live image + audio materialisation; A/B framing feedback loop |
| Deployment layer | ✅ ~88% | DeploymentEngine with 7 channels; writes Action nodes to ontology; approval-gated |
| Multi-modal deployment | ✅ ~95% | SaaS / VPC / on-prem / air-gap / edge — env-var driven, no code changes; Helm + Terraform |
| Node identity + control plane | ✅ ~95% | X.509 self-signed certs, hub-and-spoke topology, signed heartbeats, fleet registry, upgrade lifecycle |
| Policy runtime | ✅ ~95% | OPA + Python fallback; semver versioning; hash-chained audit log; drift detection |
| Federation governance | ✅ ~95% | Trust tiers, cert-based handshake, conflict resolution, topology; no raw content ever crosses boundaries |
| Image / audio / video generation | ✅ ~80% | DALL-E 3 + Stability AI; ElevenLabs + OpenAI TTS; HeyGen/Runway scripts |
| Platform publishing | ✅ ~80% | Twitter, Reddit (PRAW), Telegram, WhatsApp, Email (SMTP) — credential-gated |
| Test suite | ✅ 41% coverage | 58+ test files; pytest-cov enforced at 50% threshold |
| NTI calibration feedback loop | ✅ ~85% | Analyst feedback + weight versioning + drift detection |
| Analyst brief / report export | ✅ ~90% | JSON schema + brief generator + PDF (weasyprint) |
| Multi-tenant support | ⚠️ 65% | Schema complete (all 49 migrations); application query enforcement in progress |

---

## Milestone 1 — IDENTIFY: Make the Foundation Unbreakable ✅

**Goal:** The pipeline runs for 24 hours without crashing. Real data flows in. The dashboard shows meaningful intelligence — not empty panels.

### M1 Task List

**Pipeline Stability**
- [x] Integration test: full pipeline end-to-end with seed data
- [x] Circuit breakers + dead letter queue on all failures
- [x] Structured error context in all except blocks
- [x] Worker watchdog restart on crash

**NTI Calibration**
- [x] NTI calibration script
- [x] Signal weight adjustment from analyst feedback
- [x] Temporal decay (recency_decay_transform)
- [x] Confidence intervals on NTI output

**Dashboard — Show Real Signal**
- [x] Top-5 threats panel sorted by NTI
- [x] Pipeline health panel

**Observability**
- [x] OpenTelemetry span tracing
- [x] Alerting on CRITICAL narratives
- [x] Prometheus metrics on `/metrics`

---

## Milestone 2 — MANIPULATE: Deep Analysis Layer ✅

**Goal:** An analyst can open a single narrative, understand everything about it — who's behind it, how it spread, whether it's coordinated — and export a professional brief.

### M2 Task List

**Actor Intelligence**
- [x] Persistent actor identity across platforms (actor_registry.py, migration 0018)
- [x] Actor history tracking
- [x] Actor behavioral risk score (frequency × platform reach × CIB involvement)
- [x] Actor network graph (PageRank + community detection)

**Coordination Detection**
- [x] CIB temporal persistence across pipeline runs
- [x] Linguistic sophistication detection (paraphrase detection)
- [x] Bot indicator signals
- [x] CIB threshold calibration script

**Narrative Lifecycle**
- [x] EMERGING → GROWING → PEAK → DECLINING → DORMANT state machine
- [x] Narrative mutation detection
- [x] Propagation tree / provenance chain

**Analyst Brief**
- [x] Brief data structure (JSON schema)
- [x] Brief generator
- [x] PDF export (weasyprint HTML→PDF)
- [x] API endpoint: `GET /api/v1/narratives/{id}/brief`

---

## Milestone 3 — DEPLOY: The Differentiator ✅

**Goal:** Counter-content generated in multiple formats, routed through analyst approval, published to channels.

### M3 Task List

**Counter-Narrative Generation — Multi-Format**
- [x] Text variants: social_post, thread, article, whatsapp
- [x] Image brief: DALL-E / Stable Diffusion prompt
- [x] Audio script: ElevenLabs / TTS, SSML-hinted
- [x] Video script: HeyGen / Runway JSON
- [x] All 7 formats stored with quality score + version history

**Human-in-the-Loop Approval Workflow**
- [x] Approval queue: PENDING → APPROVED / REJECTED / EDIT_REQUESTED
- [x] Immutable approval_audit table
- [x] Dashboard: Approval Queue panel

**Platform Publishing**
- [x] Twitter/X, Reddit, Telegram, WhatsApp, Email, Webhook
- [x] DeploymentEngine with retry + exponential backoff + dead letter queue

---

## Milestone 4 — MEASURE: Feedback Loops and ROI ✅

**Goal:** Clients can see the system is working. The system learns from outcomes and improves over time.

### M4 Task List

**Effectiveness Measurement**
- [x] NTI trajectory snapshots (pre-deploy, T+24h, T+72h)
- [x] Attribution model (CAUSAL / CONTRIBUTING / ORGANIC_DECAY)
- [x] Per-channel reach estimates

**A/B Testing**
- [x] 2-variant deployment + engagement tracking
- [x] Fisher's exact test for statistical significance
- [x] Winning framing fed back into generation prompts

**NTI Calibration Feedback Loop**
- [x] POST /api/v1/narratives/{id}/feedback
- [x] Batch recalibration + score drift alerting

**Client ROI Dashboard**
- [x] NTI trajectory chart with causal attribution
- [x] ROI metrics: MTTD, MTTR, effectiveness rate, reach

---

## Phase 5 — Production Hardening ✅

*Completed across five engineering sub-phases.*

- Load testing (`scripts/load_test.py`, p95 < 2000ms)
- Prometheus + Grafana + Jaeger observability
- LLM cost benchmarking
- `RUNBOOK.md` + `docs/SLA.md` + `docs/INCIDENT_RESPONSE.md`
- Image + audio generation live (DALL-E 3 / ElevenLabs)
- Multi-tenant schema (migration 0022)
- TOTP/MFA for dashboard (RFC 6238)
- Automated backup validation
- Data retention worker
- SOC 2 Type I readiness documentation

---

## Phase 7 — Deployment Architecture + Governance ✅

**Goal:** NOS operates identically across SaaS, VPC, on-premises, air-gap, and edge deployments. Every node is verified, every policy is enforced, every intelligence exchange is governed.

**CA Determination (2026-03-22):** *"Distributed intelligence infrastructure with sovereign control and governed federation. Meets the threshold for Palantir-class system architecture."*

| Sub-phase | Status | What Was Built |
|-----------|--------|---------------|
| 4A–4D — Multi-modal deployment | ✅ Done | LLM provider abstraction (OpenRouter/Ollama/Stub), offline model bundling, docker-compose profiles (airgap/edge), K8s+Helm (4 profiles), Terraform modules, OPA policies, Istio mTLS, federation agent (opt-in), on-prem installer |
| 5A — Control Plane Core | ✅ Done (CA-accepted) | Node identity (X.509 RSA-2048, SHA-256 fingerprint), cert-based auth (`node_auth.py`), hub-and-spoke topology, deployment registry, operation lifecycle (pending→running→success/failed), signed heartbeats, 3-layer telemetry |
| 5B — Policy Runtime | ✅ Done (CA-accepted) | OPA+Python hybrid engine, semver policy versioning, hash-chained audit log (SHA-256 chain), drift detection, policy acknowledgment, append-only immutable storage |
| 5C — Federation Governance | ✅ Done (CA-accepted) | Trusted node registry, two-round handshake with cert exchange, trust tier enforcement (Tier -1 hard block), doctrine-exact conflict resolution (higher score/recency wins), topology exposure, full signal audit log |

**Schema version:** v49 | **Migrations:** 0043–0049 (data lineage, RBAC, deployment registry, policy versions, telemetry expansion, audit integrity, federation)

**Architecture reference:** [docs/architecture/CONTROL_PLANE_AND_FEDERATION.md](docs/architecture/CONTROL_PLANE_AND_FEDERATION.md)

---

## Phase 6 — Ontology: Building the Brain Layer ✅

**Goal:** Evolve the system from a data pipeline into a **live, structured, queryable reality model** — Palantir-grade ontology. Every entity, relationship, behavior, and action modeled as a typed graph object that machines can reason over.

**Progress as of 2026-03-20:**

| Sub-phase | Status | What Was Built |
|-----------|--------|---------------|
| 0 — V-Dem/V-Party purge | ✅ Done | Removed all external political index dependency; NTI actor_risk signal is now 100% behavioral |
| 1 — World model v2 | ✅ Done | Campaign, Platform, Content as typed nodes (migration 0024); 19 platforms pre-seeded with risk weights |
| 2 — Relationship vocabulary | ✅ Done | SPREADS_ON, INFLUENCES edges; `get_narrative_platforms()`, `get_actor_influence_network()`, `get_campaign_graph()` |
| 3 — Temporal query layer | ✅ Done | `get_ego_graph_at()`, `get_relationship_timeline()`, `get_narrative_growth_curve()`, `get_actor_activity_timeline()` |
| 4 — Location + Psych Vector nodes | ✅ Done | `ont_locations`, `ont_psych_vectors` (migration 0025); EVOKES/OBSERVED_IN edges; `get_narrative_emotions()`, `get_location_narratives()` |
| 5 — Action layer | ✅ Done | `ont_actions` (migration 0026); `action_writer.py`; RESPONDED_TO/TARGETED_ACTOR; `infer_effectiveness_edges()`; `get_action_effectiveness()` |
| 6 — Semantic + hybrid query | ✅ Done | `semantic_query.py` — embed+graph hybrid search; `get_emerging_narratives()`; 6 new API endpoints |
| 7 — Event node + TRIGGERS | ✅ Done | `ont_events` (migration 0027); `infer_trigger_edges()` with pre-positioning detection; `get_event_narratives()`, `get_narrative_triggers()` |
| 8 — Entity resolution upgrade | ✅ Done | Embedding cosine Tier 3 (all-MiniLM-L6-v2 + bigram fallback); `ont_actor_embeddings`, `ont_actor_handles` (migration 0028) |
| 9 — Multi-tenant ontology | ✅ Done | `tenant_id` on all ont_* tables (migration 0029); `get_graph_stats(tenant_id)`; pipeline stamps tenant |

**Ontology coverage as of 2026-03-20:**
- Object types: 9 of 9 (Actor, Narrative, Campaign, Platform, Content, Location, PsychVector, Action, Event)
- Relationships: 14 of 14 (all planned relationship types implemented)
- Temporal layer: 90% — queries, timelines, growth curves, ego-graph-at-T
- Action layer: 100% — Action nodes, effectiveness inference, API endpoints
- Semantic query: 100% — hybrid search, emerging narratives, emotion/trigger APIs
- Entity resolution: 90% — embedding Tier 3 with graceful bigram fallback
- Multi-tenant: 80% — schema complete; query enforcement active in stats/graph

> Full phase-by-phase task breakdown: see [docs/ONTOLOGY_ROADMAP.md](docs/ONTOLOGY_ROADMAP.md)

---

## Technical Debt

| Debt Item | Target | Priority | Status |
|---|---|---|---|
| spaCy NER disabled (pydantic.v1 conflict) | Post-Phase 7 | MEDIUM | Regex fallback active |
| ~~V-Dem/V-Party serving mock data~~ | Phase 6.0 | — | **REMOVED — replaced with behavioral signals** |
| Workers are single-machine threads | Post-Phase 7 | MEDIUM | Redis queue production-validated |
| No API versioning (prefix exists, no negotiation) | Post-Phase 7 | LOW | — |
| Multi-tenant query enforcement | Post-Phase 7 | HIGH | Schema done (all 49 migrations); application layer pending |
| ~~Ontology action layer missing~~ | Phase 6.5 | — | **DONE** |
| ~~Entity resolution uses bigram overlap~~ | Phase 6.8 | — | **DONE — embedding Tier 3 with bigram fallback** |
| Test coverage below threshold | Post-Phase 7 | MEDIUM | Currently 41%; threshold enforced at 50% (fail gate active) |
| Streamlit dashboard (prototype-grade UI) | Post-funding | HIGH | Enterprise requires custom web app |
| Async pipeline (currently sync/blocking) | Post-funding | HIGH | Celery/workers redesign deferred |
| Certificate lifecycle management | Phase 8 | MEDIUM | Rotation/expiry/revocation not yet formalized |
| Federation rate limiting + abuse protection | Phase 8 | MEDIUM | Deferred — no active federation peers yet |
| NTI calibration | Operational | HIGH | Code-complete; awaiting ~200 scored narratives in pipeline |

---

## What We Are NOT Building Yet

Explicitly deferred until post-Phase 7 or post-funding:

- ~~Kubernetes / distributed workers~~ — **DONE (Phase 7): full Helm + k8s manifests + Terraform**
- Multi-tenant SaaS billing and provisioning
- Mobile app or native desktop client
- Full async pipeline (Celery/workers redesign)
- FedRAMP certification (requires dedicated security engineering team)
- Real-time streaming pipeline (Kafka-native; Redis queue is the bridge)
- ~~Full V-Dem / V-Party political dataset~~ (removed — dependency eliminated)
- Certificate revocation lists (CRL) — deferred, self-signed certs auto-rotate on expiry
- Federation signal rate limiting and abuse protection — deferred, no active peers yet

---

## How to Work Against This Roadmap

1. **Never build outside the current phase** without explicitly pausing and updating this document.
2. **Every PR / change touches one concern** — don't mix stability fixes with new features.
3. **Write the test before closing the task** — if there's no test, the task isn't done.
4. **Observatory-first** — if you add a new module, add its metrics/logs in the same change.
5. **Ontology-first design** — new entities and relationships go into the ontology layer before anywhere else.
6. **Behavioral signals only** — no external political indices. All scoring from observed behavior.

---

*Last updated: 2026-03-22*
*Milestones: M1 ✅ M2 ✅ M3 ✅ M4 ✅ Phase 5 (Hardening) ✅ Phase 6 (Ontology) ✅ Phase 7 (Control Plane + Federation) ✅ Complete*
*Schema version: v49 | Migrations: 49 | Collectors: 25 | API endpoints: 80+ | Ontology objects: 9 typed | Relationship types: 14*
*CA determination: "Distributed intelligence infrastructure with sovereign control and governed federation"*
