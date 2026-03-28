# Narrative OS (NOS) - Market Readiness Upgrade TODO

**From:** Chief Architecture  
**To:** Product, Engineering, Design, GTM  
**Purpose:** Define the upgrade backlog required for Narrative OS to reach enterprise-grade claim readiness comparable to mature competitive platforms, without deviating from the Narrative OS mission  
**Date:** 2026-03-23  
**Classification:** Internal / Strategic Execution Backlog  
**Last Updated:** 2026-03-24

---

## 1. Mission Lock

This program is **not** intended to turn Narrative OS into a generic OSINT dashboard.

Narrative OS must remain focused on:

- narrative detection
- narrative investigation
- counter-narrative creation
- governed response deployment
- response effectiveness measurement

We may adopt market maturity patterns from broader intelligence products, but we must not drift into:

- generic feed aggregation as the primary product
- widget-count vanity without operator value
- breadth-first expansion that weakens the narrative workflow
- unsupported public claims that exceed proven system capability

Architectural rule:

> Every upgrade in this document must strengthen the `Detect -> Investigate -> Respond -> Measure` mission.

---

## 2. Strategic Outcome

At completion, Narrative OS should be able to credibly claim:

- a unified narrative decision system
- multi-source narrative detection and prioritization
- narrative-centric investigation with provenance and actor/campaign context
- AI-assisted multi-format counter-narrative generation with human approval
- governed deployment and channel readiness controls
- measurable post-response outcome tracking
- enterprise-grade trust, auditability, and operational packaging

---

## 3. Claim Readiness Model

### Tier A - Can Claim Publicly After This Program

- multi-source narrative detection
- narrative prioritization and scoring
- narrative investigation and case-file workflow
- AI-assisted response generation
- approval and deployment governance
- response effectiveness measurement
- analyst operating console for narrative operations

### Tier B - Can Claim Only After Measured Proof

- near-real-time monitoring
- scaled connector coverage
- reliable alerting and escalation
- channel-integrated deployment automation
- enterprise-ready governance and audit
- campaign recurrence and prediction

### Tier C - Do Not Claim Until Hard Evidence Exists

- exact provider counts
- exact widget/module counts as a value claim
- real-time guarantees
- causal impact guarantees in public-facing copy
- autonomous operations
- broad OSINT superiority claims

---

## 4. Chief Architect Upgrade TODO

## Workstream A - Source Coverage Maturity

**Goal:** Reach credible breadth without losing narrative focus

- [x] Create a formal source connector inventory
- [x] Classify connectors by:
  - [x] platform
  - [x] collection method
  - [x] refresh cadence
  - [x] reliability
  - [x] compliance status
  - [x] owner
- [x] Define connector health monitoring for every source
- [x] Add freshness SLA targets per source class
- [x] Add connector-level run history and degraded-mode visibility
- [x] Separate `supported`, `experimental`, and `planned` connectors
  Current status: source summary and capability catalog now expose clear `supported`, `experimental`, and `planned` separation, with `planned` held as roadmap inventory rather than marketed capability.
- [x] Build a connector scorecard for public claim readiness
- [x] Add source onboarding templates so new connectors are repeatable
- [x] Add source normalization standards across all ingested content
- [x] Add provenance preservation from source -> event -> narrative
  Current status: analyst briefs and exported evidence packs carry provenance context, evidence samples, and lineage-report coverage, generation/deployment/outcome workflows record downstream lineage, and the narrative pipeline records label-stage plus matched event-to-narrative lineage for resolvable activity records.

**Why this matters**

- Enables credible breadth claims
- Improves trust in ingestion
- Prevents "we support it" claims without operational proof

---

## Workstream B - Narrative Detection and Prioritization Depth

**Goal:** Make our narrative detection layer strong enough to outperform generic monitoring products

- [x] Formalize narrative formation pipeline stages
- [x] Add detection-quality evaluation set
- [x] Add evaluation for:
  - [x] clustering quality
  - [x] label quality
  - [x] duplication rate
  - [x] false merge rate
  - [x] false split rate
- [x] Strengthen NTI explainability outputs
- [x] Add score-driver transparency everywhere a narrative is prioritized
  Current status: reusable priority explanation and escalation logic now exist in the API, command view, and live investigate case file, covering the active prioritization surfaces used by operators.
- [x] Add narrative escalation policies tied to NTI and confidence
- [x] Add alert thresholds for:
  - [x] surge
  - [x] mutation
  - [x] campaign recurrence
  - [x] cross-platform spread
  - [x] high-risk actor linkage
- [x] Add operator-tunable prioritization profiles
- [x] Add narrative watchlists and mission watchlists

**Why this matters**

- This is our real product edge versus broad monitoring dashboards
- Moves us toward defensible narrative-intelligence claims

---

## Workstream C - Investigation Superiority

**Goal:** Make the case-file experience materially stronger than a generic intelligence dashboard

- [x] Complete narrative-scoped propagation views
- [x] Complete narrative-scoped mutation views
- [x] Complete narrative-scoped campaign linkage
- [x] Complete narrative-scoped actor linkage
- [x] Add evidence-to-claim traceability inside case files
- [x] Add narrative chronology with key inflection markers
- [x] Add “what changed” narrative mutation summaries
- [x] Add comparison between related narratives / competing frames
- [x] Add operator annotations to case files
- [x] Add saved investigation snapshots
- [x] Add exportable evidence packs for case files
- [x] Add confidence and completeness logic to every major investigative subpanel
  Current status: case-file, evidence, propagation, campaign, coordination, actor, and lower ontology-heavy investigative panels now show scoped trust and completeness cues in the active operator workflow.

**Why this matters**

- Enables stronger investigation claims
- Supports analyst productivity and auditability
- Makes Narrative OS more than just "another dashboard"

---

## Workstream D - Anti-Narrative Creation Maturity

**Goal:** Reach enterprise-quality AI-assisted response generation

- [x] Create a formal response asset taxonomy
- [x] Define supported output formats by channel
- [x] Add quality evaluation framework for generated assets
- [x] Add factual review layer before approval
- [x] Add style / tone policy profiles by mission type
- [x] Add response strategy templates:
  - [x] rebuttal
  - [x] reframing
  - [x] inoculation
  - [x] clarification
  - [x] escalation dampening
- [x] Add generation trace metadata:
  - [x] prompt lineage
  - [x] source grounding
  - [x] model used
  - [x] reviewer status
- [x] Add richer multi-format support:
  - [x] short post
  - [x] thread
  - [x] statement
  - [x] briefing
  - [x] FAQ sheet
  - [x] image prompt
  - [x] audio script
  - [x] video script
  Current status: the current response catalog covers the approved multi-format set for this program, including short posts, threads, statements, briefings, FAQ sheets, image prompts, audio scripts, and video scripts.
- [x] Add AI output safety and hallucination checks
  Current status: automated safety analysis flags absolute claims, uncertain language, weak grounding, numeric claims without enough evidence, and long-form low-grounding assets for stricter human review; the approval queue surfaces hallucination-risk guidance; asset-level evaluation is available through a dedicated response-evaluation layer; and an opt-in model-verification pass is available for deeper analyst review.
- [x] Add response variant generation specifically for A/B testing

**Why this matters**

- Enables safe claims around AI-assisted counter-narrative creation
- Supports controlled scale rather than ad hoc generation

---

## Workstream E - Deployment and Action Credibility

**Goal:** Make response deployment a real product capability, not just a workflow placeholder

- [x] Build a formal deployment connector inventory
- [x] Define per-channel readiness states
- [x] Add per-channel credential validation
- [x] Add deployment retry and dead-letter policy visibility
- [x] Add deployment audit events for every action
- [x] Add rollback / suspend workflow where possible
- [x] Add stronger deployment policy engine integration
- [x] Add deployment preflight checks
- [x] Add channel fit recommendations based on asset type
- [x] Add deployment outcome ingestion from supported channels
- [x] Add deployment status normalization across all channels
- [x] Add channel-specific delivery proof storage

**Why this matters**

- Supports stronger "actionable platform" claims
- Prevents deployment claims from exceeding real operational capability

---

## Workstream F - Response Measurement and Outcome Proof

**Goal:** Make our outcome claims enterprise-defensible

- [x] Formalize response effectiveness methodology
- [x] Separate:
  - [x] observed change
  - [x] inferred contribution
  - [x] insufficient data
- [x] Add documented NTI trajectory methodology
- [x] Add channel outcome ingestion where available
  Current status: outcome ingestion is live, audit-backed, normalizes common channel telemetry such as views, impressions, engagements, clicks, and shares into a consistent proof structure, and carries those normalized metrics into channel, format, and strategy summaries.
- [x] Add response performance baseline comparisons
- [x] Add per-strategy effectiveness summaries
- [x] Add per-format effectiveness summaries
- [x] Add per-channel effectiveness summaries
- [x] Add outcome maturity windows and visible data age logic
- [x] Add confidence labels to outcome interpretation
- [x] Add internal validation for attribution quality
- [x] Add operator-facing “what to do next” logic from outcome state

**Why this matters**

- This is critical to support claims beyond simple monitoring
- Strong measurement is one of the clearest differentiators for Narrative OS

---

## Workstream G - Trust, Governance, and Enterprise Defensibility

**Goal:** Reach enterprise-grade confidence for internal and external claims

- [x] Add a formal claim-to-evidence mapping model
- [x] Add source provenance to every exported artifact
  Current status: analyst brief export, structured brief API output, generated JSON analyst briefs, evidence-pack export, and asset-level response evaluation include provenance or lineage context across the primary exported operator artifacts.
- [x] Add reviewer attribution across approvals and edits
- [x] Add policy state visibility everywhere an action can occur
- [x] Add system vs human decision markers everywhere relevant
- [x] Add tenant-safe audit export
- [x] Add data retention and deletion policy support
- [x] Add compliance notes per connector and deployment channel
- [x] Add trust scorecards for major workflows
- [x] Add governance review checklist for public claims
- [x] Add red-team review for AI-generated response risk

**Why this matters**

- Required for enterprise, public-sector, and high-trust environments
- Required before strong public marketing claims

---

## Workstream H - Product Packaging and Commercial Readiness

**Goal:** Turn system capability into productized, claimable offerings

- [x] Define product editions / packages
- [x] Define supported mission templates
- [x] Create a public-facing capability catalog
- [x] Create claim-safe website copy by capability tier
- [x] Create screenshot-ready demo flows
- [x] Create named operating packages, for example:
  - [x] narrative monitoring
  - [x] influence response
  - [x] executive briefings
  - [x] incident communications support
- [x] Create a formal “supported today / roadmap / experimental” matrix
- [x] Create internal claim approval workflow for marketing language
- [x] Build metric-backed proof points we are willing to publish
- [x] Add plan for referenceable case studies and benchmark evidence

**Why this matters**

- Product maturity is not just engineering completeness
- We need claimable units, not just hidden backend capability

---

## Workstream I - Dashboard and UX Maturity Beyond Refactor

**Goal:** Move from redesigned workflow to market-ready operator experience

- [x] Reduce remaining compatibility clutter in `dashboard.py`
- [x] Normalize old encoded comments/headings
- [x] Add better cross-view transitions than tab-only navigation
- [x] Add operator breadcrumbs and next-step shortcuts
- [x] Add stronger command-center summarization
- [x] Add mission presets in the operator sidebar
- [x] Add bookmarkable narrative workspaces
- [x] Add faster refresh/focus flows
- [x] Add executive mode / analyst mode / admin mode presentation layers
- [x] Add presentation-quality screenshots and clean demo states
  Current status: presentation mode and storyboard-driven demo states exist, a formal screenshot shot list is documented, a machine-readable demo storyboard pack is exposed for repeatable capture planning, and curated presentation assets are now generated under `docs/product/demo_assets/generated`.

Progress note:
- Capability readiness scorecards are now surfaced in the `System Console` using runtime capability inventory, source scorecards, and deployment validation state.

**Why this matters**

- Mature competitors often win partly on packaging and operator feel
- We should preserve our stronger workflow model and also polish delivery

---

## Workstream J - Public Claim Readiness Operations

**Goal:** Ensure every claim is backed by evidence, metrics, and operational proof

- [x] Create a public-claims registry
- [x] Tag each claim as:
  - [x] can claim now
  - [x] can claim after validation
  - [x] do not claim
- [x] Assign evidence owner for every claim
- [x] Define benchmark metrics required before publishing numbers
- [x] Add internal approval process for numeric and competitive claims
- [x] Add quarterly claim review process
- [x] Add architecture signoff for enterprise/mission-critical claims

**Why this matters**

- Prevents over-claiming
- Keeps marketing, product, and engineering aligned

---

## 5. Priority Order

### Phase 1 - Defensibility First

- [x] Workstream G - Trust, Governance, and Enterprise Defensibility
- [x] Workstream F - Response Measurement and Outcome Proof
- [x] Workstream B - Narrative Detection and Prioritization Depth

### Phase 2 - Product Strengthening

- [x] Workstream C - Investigation Superiority
- [x] Workstream D - Anti-Narrative Creation Maturity
- [x] Workstream E - Deployment and Action Credibility

### Phase 3 - Breadth and Packaging

- [x] Workstream A - Source Coverage Maturity
- [x] Workstream H - Product Packaging and Commercial Readiness
- [x] Workstream I - Dashboard and UX Maturity Beyond Refactor

### Phase 4 - Public Claim Readiness

- [x] Workstream J - Public Claim Readiness Operations

---

## 6. What We Should Borrow vs Not Borrow

### Borrow

- [x] countable capability catalogs
- [x] prebuilt mission packages
- [x] stronger packaging and website clarity
- [x] polished operator workflows
- [x] connector and module inventory discipline
- [x] stronger public proof discipline

### Do Not Borrow

- [x] breadth-first generic dashboard sprawl
- [x] widget count as a substitute for workflow quality
- [x] vague "AI intelligence" claims without trust controls
- [x] unsupported real-time or autonomy claims
- [x] category drift away from narrative operations

---

## 7. Chief Architect Closing Direction

Narrative OS should not attempt to win by becoming a broader but weaker intelligence dashboard.

It should win by becoming:

> the most operationally coherent system for narrative detection, investigation, counter-narrative generation, governed response, and outcome measurement

That means our path to higher-level claims is:

- more proof, not just more features
- more productization, not just more modules
- more governance, not just more AI
- more mission clarity, not more category drift

If executed correctly, this program will let us reach the **market maturity** of products like SitDeck while preserving a stronger and more differentiated product identity.

