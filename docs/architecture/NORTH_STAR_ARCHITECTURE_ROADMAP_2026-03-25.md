# Narrative OS
## North Star Architecture Roadmap
### Confidential | 2026-03-25 | Chief Architect Program

---

## 1. North Star

Narrative OS will become the most capable narrative intelligence and response platform ever built — outperforming any known commercial, government, or adversarial equivalent on detection speed, attribution depth, modeling accuracy, deployment reach, and measurable effect.

The system will be able to:

- detect emerging narratives across the full public internet in under 60 seconds,
- attribute them to actors, bot clusters, and coordinating infrastructure with evidence-backed confidence,
- model how narratives mutate, spread, and gain traction — and predict where they go next,
- generate channel-native response assets under full governance and policy control,
- deploy approved responses through owned and partner distribution channels at scale,
- and prove — causally, not just correlatively — whether the response changed the information environment.

The technical objective is a closed-loop operational platform:

`Detect → Attribute → Model → Generate → Approve → Deploy → Measure → Learn`

That loop, running faster and more accurately than any adversary can operate, is the product.

**The credible top-level claim, fully realized:**

> Narrative OS detects coordinated information threats before they reach scale, identifies who is behind them, generates governed counter-responses, deploys them through real distribution channels, and proves they worked — end to end, faster than any alternative system in existence.

---

## 2. Architectural Definition

Narrative OS is:

**A governed intelligence operating system for real-time narrative surveillance, adversarial actor attribution, predictive threat modeling, and measurable counter-response deployment.**

It is not a feed reader. It is not a dashboard. It is not a content generator. It is a full-spectrum information operations platform with a closed feedback loop between threat detection and response effect.

The distinguishing properties that make the top-level claim credible:

- **Speed** — sub-60-second detection latency on any narrative entering the top 1,000 sources globally
- **Depth** — cross-platform identity resolution linking the same actor across Reddit, X, Telegram, and infrastructure
- **Prediction** — trajectory forecasting that gives operators 24–72 hours of lead time before a narrative peaks
- **Reach** — owned and partner deployment channels with measurable audience coverage
- **Proof** — measurement methodology that isolates response contribution from organic discourse shift
- **Governance** — every action policy-gated, auditable, and reversible — no autonomous deployment without human sign-off

---

## 3. Capability Stack

The platform requires five production-grade capability layers. Each is necessary. None is sufficient alone.

---

### Layer 1 — Detection

**Goal:** Know that a narrative exists before it becomes widespread. Achieve awareness before adversaries achieve reach.

**Target milestone:** Sub-60-second detection latency on any narrative entering the top 1,000 global sources. Ingest throughput of 100,000+ normalized posts per minute at steady state.

**Required capabilities:**

- Real-time streaming ingestion via WebSocket, SSE, and platform push APIs — not polling
- Collectors for every tier-1 and tier-2 platform: Reddit, X/Twitter, YouTube, TikTok, Instagram, Telegram, Facebook, Bluesky, Truth Social, Gab, 4chan, Hacker News, LinkedIn, Mastodon instances, global news via GDELT, RSS at 500+ sources simultaneously
- Common Crawl integration for historical baseline and narrative origin tracing
- Dark web and fringe platform monitoring (Telegram channels, 4chan /pol/, fringe forums) as early-warning signal
- Stream normalization into canonical event schema — same schema regardless of source
- Near-duplicate detection and deduplication at ingest time, not post-hoc
- Source trust scoring, freshness SLAs, and collector health monitoring
- Replayable raw evidence storage — every original post stored immutably for audit and replay

**Current state:** Collectors exist but are mostly polling-based stubs. Throughput is orders of magnitude below target. No streaming ingest. No Telegram, 4chan, or fringe coverage.

**Repo areas:**

- `app/collectors/` — all collector modules
- `app/pipeline/ingestion_pipeline.py`
- `app/services/source_registry.py`
- `app/services/runtime_capabilities.py`
- New: `app/collectors/streaming/` — streaming adapter layer
- New: `app/collectors/darkweb_collector.py` — Telegram MTProto, fringe forum scrapers

---

### Layer 2 — Attribution

**Goal:** Know who is behind the narrative and how the coordinating network is structured. Move from "this content exists" to "this actor cluster is running this campaign."

**Target milestone:** Identify a coordinated inauthentic network within 4 hours of campaign launch, with evidence-backed confidence score and infrastructure linkage.

**Required capabilities:**

- **Cross-platform identity resolution** — link the same actor across Reddit, X, Telegram, and forums using username hashes, writing style fingerprints, posting time patterns, and device/browser signatures
- **Bot cluster detection** — coordinated behavior graphs: same content windows, similar account age distributions, synchronized posting intervals, follower graph anomalies
- **Infrastructure attribution** — shared short URLs, image perceptual hashes, domain registration patterns, hosting ASN correlation, reused campaign hashtags
- **Behavioral fingerprinting** — per-actor writing style model (n-gram distribution, punctuation patterns, syntactic habits) that survives account deletion and rebirth
- **Actor graph as a first-class live data structure** — not a downstream report, but a queryable persistent graph updated in real time (Neo4j or Postgres with recursive CTEs)
- **Influence pathway mapping** — identify which nodes in the actor graph are the highest-leverage amplifiers for a given narrative
- **Campaign recurrence detection** — recognize when the same coordinating infrastructure relaunches a dormant campaign under new framing

**Current state:** Actor detection is LLM-only NER with no ground-truth platform identity resolution. No cross-platform linkage. No infrastructure attribution. Actor graph exists in schema but not as a live graph primitive.

**Repo areas:**

- `app/intelligence/actor_detector.py`
- `app/intelligence/actor_registry.py`
- `app/intelligence/actor_network.py`
- `app/intelligence/narrative_actor_graph.py`
- `app/intelligence/cib_detector.py`
- `app/intelligence/bot_detector.py`
- New: `app/intelligence/identity_resolver.py` — cross-platform identity linkage
- New: `app/intelligence/infrastructure_attribution.py` — URL/domain/media hash correlation

---

### Layer 3 — Modeling

**Goal:** Know where the narrative is going, who it is targeting, and what the highest-leverage intervention point is.

**Target milestone:** Forecast a narrative reaching CRITICAL status 48 hours before it does, with >70% precision. Identify susceptible audience clusters before the narrative reaches them.

**Required capabilities:**

- **Trajectory forecasting** — time-series model on NTI scores predicting 24/48/72-hour threat level; trained on historical narrative arcs with known outcomes
- **Mutation tracking** — semantic drift graph showing how a narrative's framing evolves as it crosses platforms and actors; flags deliberate reframing by coordinating actors
- **Susceptibility modeling** — audience cluster analysis: who is being targeted, what prior engagement patterns make them susceptible, what framing is most likely to land with each cluster
- **Velocity decomposition** — separate organic velocity from artificially amplified velocity; the difference reveals whether suppression or counter-narrative is the right response lever
- **Leverage-node identification** — within the actor graph, which nodes are the amplification chokepoints; removing or countering one high-leverage node may collapse a campaign faster than broad-front response
- **Cross-campaign pattern recognition** — detect when multiple apparently separate narratives are coordinated components of a single larger campaign
- **NTI as a predictive instrument, not just a score** — the Narrative Threat Index should output a forecast distribution, not a point score

**Current state:** NTI is computed retrospectively. No forecasting. No mutation graph. No susceptibility modeling. Velocity tracking exists but does not decompose organic vs. artificial amplification.

**Repo areas:**

- `app/intelligence/nti.py`
- `app/intelligence/nti_models.py`
- `app/intelligence/narrative_velocity.py`
- `app/intelligence/narrative_mutation.py`
- `app/intelligence/narrative_propagation.py`
- `app/intelligence/narrative_campaigns.py`
- `app/intelligence/narrative_clustering.py`
- `app/intelligence/narrative_lifecycle.py`
- New: `app/intelligence/trajectory_forecaster.py` — time-series threat prediction
- New: `app/intelligence/susceptibility_model.py` — audience vulnerability clustering
- New: `app/intelligence/leverage_analyzer.py` — chokepoint identification in actor graph

---

### Layer 4 — Generate, Approve, Deploy

**Goal:** Turn intelligence into governed response assets and release them through real distribution channels at operational speed.

**Target milestone:** From narrative detection to live counter-content deployed across 5 platforms in under 15 minutes, with full audit trail.

This is the largest gap and the hardest layer. Everything above is intelligence. This is where capability becomes reach. Reach is what makes the top-level claim credible.

#### 4a. Content Generation

**Required capabilities:**

- Per-platform format generator: X thread, Reddit long-form, YouTube script, short-form video brief, newsletter paragraph, press talking points, SMS alert
- Tone adaptation engine: authoritative, conversational, peer-to-peer, expert testimony, community voice — matched to target audience cluster from Layer 3
- Multi-language output with cultural adaptation, not just translation — narrative framing is culturally specific
- A/B variant generation: multiple framings of the same counter-narrative for simultaneous testing
- Claim-specific evidence injection: every generated asset automatically backed by sourced evidence from the evidence pack
- Quality scoring, factual consistency check, and tone compliance before approval queue entry

#### 4b. Distribution Infrastructure

**This is the capability gap that separates "we can generate content" from "we can influence discourse."**

Required distribution channels:

- **Owned channels:** direct API integrations to X/Twitter, Reddit (community management accounts), YouTube channel management, LinkedIn, Facebook Pages, Instagram
- **Partner channels:** webhook integrations with fact-checking organizations, trusted media partners, NGO networks, and government communications offices
- **Broadcast channels:** email/newsletter to subscriber networks, SMS via Twilio for high-urgency alerts, push notification to mobile apps
- **Seeding strategy:** relationship map of high-reach accounts who can organically amplify without appearing coordinated — the distribution network is a first-class asset that must be cultivated alongside the technology

Note: distribution reach is partially a business development problem, not only an engineering one. The technology must be ready to support those relationships when they exist.

#### 4c. Approval at Operational Speed

At scale, the current manual approval queue becomes the bottleneck. Required:

- Auto-approve for low-risk, pre-approved response templates against known narrative archetypes
- One-click mobile approval for senior analyst — push notification with full context, single action
- Tiered approval: template responses auto-release, novel responses require human review, high-risk responses require dual sign-off
- Pre-built playbooks for the 50 most common narrative types — detection triggers playbook selection, playbook auto-populates assets, analyst approves in one action

**Repo areas:**

- `app/response/`
- `app/services/response_run_manager.py`
- `app/services/response_policy.py`
- `app/services/approval_queue.py`
- `app/deployment/`
- `app/deployment/channels/`
- `app/services/deployment_controls.py`
- New: `app/deployment/channels/twitter_adapter.py`
- New: `app/deployment/channels/reddit_adapter.py`
- New: `app/deployment/channels/youtube_adapter.py`
- New: `app/deployment/channels/email_adapter.py`
- New: `app/deployment/channels/sms_adapter.py`
- New: `app/services/playbook_engine.py` — pre-built response playbooks

---

### Layer 5 — Measurement

**Goal:** Prove — with causal confidence, not just observed correlation — that the response changed the information environment.

**Target milestone:** Demonstrate measurable narrative velocity reduction in a documented case study, with a causal attribution model that isolates response contribution from organic discourse shift.

This is the hardest layer technically. Causal attribution in complex information environments is an unsolved research problem. The approach must be honest about confidence levels while still being operationally useful.

**Required capabilities:**

- **Narrative suppression score** — measures velocity decay of the target narrative after response deployment, compared against the pre-response trend baseline
- **Counter-narrative adoption rate** — tracks how far response content spreads organically vs. seeded; organic spread is the real influence signal
- **Sentiment shift measurement** — before/after sentiment on the target topic across platforms, segmented by audience cluster
- **Reach vs. impact separation** — distinguish impressions (people saw it) from engagement (people reacted) from adoption (people repeated the framing) from behavior change (measurable downstream action)
- **Causal heuristics with confidence labels** — use synthetic control or difference-in-differences methods where possible; label all causal claims with confidence bounds, not point estimates
- **Closed-loop learning** — measurement outputs feed back into the generation layer: what framing worked, what tone worked, what channel worked, what timing worked — this data trains the next response
- **Strategy-level performance history** — over time, build a ground-truth dataset of which response strategies work against which narrative archetypes, so future responses start from evidence rather than judgment

**Repo areas:**

- `app/services/response_effectiveness.py`
- `app/services/response_evaluation.py`
- `app/services/response_learning.py`
- `app/services/roi_metrics.py`
- `app/intelligence/radar_report.py`
- `app/services/trajectory_recorder.py`
- New: `app/intelligence/causal_attribution.py` — synthetic control / DiD measurement
- New: `app/intelligence/adoption_tracker.py` — organic spread measurement

---

## 4. External Signal Layer — Market Intelligence Scout

One additional capability layer sits upstream of Detection: an external market intelligence scout that monitors public discourse on the open internet and surfaces divergences before the internal pipeline sees them.

**Architecture:** last30days-style multi-platform research aggregation, running as a scheduled nightly worker, querying tracked topics and entities across Reddit, X, YouTube, Hacker News, Polymarket, and web search. Outputs normalized findings into a `TrendIntelRecord` schema.

**Schema:**
```
TrendIntelRecord:
  topic: str
  source: str
  claim: str
  sentiment: float        # -1.0 to 1.0
  confidence: float
  evidence_url: str
  captured_at: datetime
  narrative_id: int | None
```

**Divergence detection:** a dedicated ruleset compares internal NTI confidence against external sentiment on the same topic. When they materially diverge — internal says LOW, external shows high-engagement negative chatter — an alert fires before the narrative has entered the main pipeline. This gives operators a 6–24 hour early-warning window.

**Hard constraints:** external chatter is one upstream evidence source. It does not override the ontology, the NTI score, or the approval logic. It feeds the analyst workspace, not the deployment pipeline, but can feed if analyst wants.

**Repo areas:**

- New: `app/workers/trend_scout_worker.py`
- New: `app/storage/trend_intel_repository.py`
- New: `app/intelligence/external_signal_divergence.py`
- New: `frontend/app/trends/page.tsx` — External Trend Watch panel

---

## 5. Required Platform Backbone

To support the full capability stack at production throughput, the infrastructure must be:

### Data plane

- PostgreSQL as system of record
- `pgvector` for embedding retrieval and semantic similarity at scale
- Redis for queues, rate limiting, pub/sub, and short-lived coordination
- Object storage (S3-compatible) for raw evidence, media artifacts, and export packages
- Neo4j or graph-extended Postgres for the live actor and campaign graph
- Time-series tables or a dedicated time-series store (TimescaleDB) for NTI trajectory data

### Ingestion plane

- Streaming collectors alongside batch collectors — separate runtime tracks
- Per-source freshness SLAs with automated alerting on breach
- Source trust and compliance metadata per collector
- Dead-letter queue with replay for every failed ingestion event
- Platform-level rate limit recovery with exponential backoff and circuit breakers
- Target throughput: 100,000+ normalized events per minute at peak

### Intelligence plane

- Versioned canonical event schemas — every schema change is a migration, not an in-place edit
- Versioned intelligence object schemas for narratives, actors, campaigns, and NTI
- Model registry with evaluator metadata and version tracking
- Confidence propagation — every derived object carries the confidence and evidence chain of its inputs
- Feature store for cross-model reuse: actor risk features used in both bot detection and NTI computation

### Action plane

- Governed approval queue with tiered routing
- Policy runtime: data-driven, runtime-evaluated, not a static checklist
- Channel execution fabric with per-channel adapters, idempotency keys, and retry logic
- Deployment audit chain: every release action immutably logged with actor, policy state, and content hash
- Rollback capability on every deployment

### Measurement plane

- Event-sourced deployment outcomes — every post-deployment signal appended, never overwritten
- Response-effect dashboards visible in the operator workflow, not only in analytics pages
- Strategy and format-level performance history queryable by narrative archetype
- Feedback pipeline from measurement → generation strategy, closing the loop

---

## 6. Build Order

### Phase 1 — Backbone hardening (now)

- Finalize canonical schemas across all services
- Consolidate queue and worker orchestration
- Tighten source registry and freshness SLAs
- Complete raw evidence retention pipeline
- Migrate from SQLite to full Postgres + pgvector + Redis stack where not already done

### Phase 2 — Detection depth and streaming (M1)

- Streaming collector layer — replace polling with push/stream where platform APIs support it
- Expand collector coverage to Telegram, 4chan, fringe forums, GDELT
- Source trust scoring calibration
- Throughput target: 10,000 events/minute minimum

### Phase 3 — Attribution hardening (M2)

- Cross-platform identity resolution — behavioral fingerprinting + username hashing
- Bot cluster detection on coordinated behavior graphs
- Infrastructure attribution — URL/domain/media hash correlation
- Actor graph promoted to live, queryable first-class data structure

### Phase 4 — Modeling and forecasting (M3)

- Mutation tracking — semantic drift graph per narrative
- Trajectory forecasting — time-series NTI prediction with 48-hour horizon
- Susceptibility clustering — audience vulnerability modeling
- Leverage-node analysis on actor graph

### Phase 5 — Governed response production (M4)

- Playbook engine for known narrative archetypes
- Per-platform format generators with tone adaptation
- Multi-language generation
- Mobile-optimized one-click approval
- Channel adapter buildout: X, Reddit, YouTube, email, SMS

### Phase 6 — Distribution reach (M5)

- Owned channel API integrations live and tested
- Partner channel webhook integrations
- Seeding strategy and amplification network relationship map
- Target: detection-to-deployment in under 15 minutes across 5 channels

### Phase 7 — Measurement and learning (M6)

- Pre/post baseline tracking
- Causal attribution model with confidence bounds
- Adoption and organic spread measurement
- Closed-loop feedback into generation strategy
- First documented case study with measurable outcome

---

## 7. Technical Design Rules

These rules govern every future change:

- Raw data and intelligence objects are separate and never merged in place
- Every inference carries its evidence chain and confidence score
- Every action carries its policy state and approval record
- Every deployment is idempotent, auditable, and reversible
- Every measurement is tied back to a specific response with a specific timestamp
- Every major contract is versioned — schema changes are migrations
- No feature reaches production without a defined measurement signal
- External signal never overrides internal ontology or approval logic

If a feature cannot be traced, measured, and replayed, it is not production-grade in this system.

---

## 8. Honest Gap Assessment

**What is built and solid:** Detection pipeline structure, narrative scoring framework, actor and campaign modeling schema, approval workflow, deployment control layer, operator dashboard, governance and audit infrastructure, federation controls.

**What is built but not production-grade:** Collectors (mostly polling stubs), actor attribution (LLM-only), NTI (retrospective, not predictive), deployment channels (stubbed), measurement (minimal).

**What is not built:** Streaming ingestion, cross-platform identity resolution, infrastructure attribution, trajectory forecasting, susceptibility modeling, owned distribution channels, causal measurement, playbook engine.

**The honest timeline:** The detection and modeling layers are achievable in 6–9 months with focused execution. The deployment layer requires 9–12 months plus business development work to establish distribution relationships. Full measurement capability requires 12–18 months and real operational data. The complete credible claim requires approximately 18–24 months of the above executed in order.

**The strongest credible claim today:**

> Narrative OS has the most complete governed architecture for narrative intelligence and counter-response of any known open-capability platform — with production-grade detection, attribution modeling, approval workflow, and audit infrastructure already in place.

**The claim after the roadmap is complete:**

> Narrative OS detects, attributes, models, responds to, and measures the effect of coordinated information threats faster and at greater depth than any alternative system — with full governance, auditability, and closed-loop learning across the entire operational cycle.

---

## 9. Definition of Done

The north-star architecture is complete when:

- Detection is near-real-time across the full tier-1 and tier-2 source set, latency under 60 seconds
- Attribution resolves cross-platform actor identity and coordinating infrastructure with evidence
- Modeling forecasts narrative trajectory 48 hours ahead with documented accuracy
- Generation produces platform-native, tone-adapted, multi-language response assets under governance
- Deployment reaches real audiences through owned and partner channels in under 15 minutes
- Measurement proves response effect causally, not just observationally, with confidence bounds
- Learning feeds measurement back into generation — the system improves with every operation
- The whole platform is contract-driven, schema-versioned, and end-to-end auditable

That is the finish line.
