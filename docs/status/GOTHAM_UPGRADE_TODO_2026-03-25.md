# Palantir Gotham → Narrative OS Upgrade Plan
**Date:** 2026-03-25
**Author:** Chief Architect
**Source:** Palantir Gotham architectural learnings extraction
**Purpose:** Track all features and improvements derived from Gotham analysis until fully adopted

---

## Progress Legend
- `[ ]` Not started
- `[~]` In progress
- `[x]` Complete

---

## PILLAR 1 — Graph as Primary Interface
> *Gotham Principle: The graph replaces the report. Analysts work from a living object graph, not dashboard cards.*

- [x] **1.1** Replace static radial SVG in `NarrativeGraph` with a force-directed physics graph
  - D3 force simulation with charge, link, center, and collision forces
  - File: `frontend/src/components/ui/narrative-graph.tsx`

- [x] **1.2** Make graph nodes clickable — clicking an actor node opens that actor's investigation workspace; clicking a narrative node navigates to `/narratives/{id}/investigate`

- [x] **1.3** Add edge labels on hover — show relationship type on hover of edge

- [ ] **1.4** Add graph time-scrubber — slider at bottom of graph, scrubbing through time shows how the graph evolved (nodes/edges appear/disappear based on `valid_from`/`valid_to`)
  - Backend: `GET /api/v1/ontology/ego-graph?object_id={id}&before={ts}&after={ts}` already exists
  - Frontend: add `<TimeSlider>` component wired to graph re-render

- [x] **1.5** Add graph filter controls — filter by node type (show/hide actors, narratives, campaigns), edge type, risk tier
  - Rendered as compact pill-bar above the graph

- [ ] **1.6** Add graph expand/collapse — right-click a node → "Expand neighbors" loads 1-hop connected nodes from API
  - Backend: ego graph endpoint already exists

- [ ] **1.7** Move the graph from sidebar widget to primary investigation canvas — full-width, min-height 480px in Investigate mode

- [ ] **1.8** Add "Graph" tab alongside the current Investigate/Respond/Measure tabs as a standalone graph exploration mode

---

## PILLAR 2 — Command Palette + Semantic Search
> *Gotham Principle: Search is the primary analyst entry point. Universal search understands objects, not just keywords.*

- [x] **2.1** Add global `Cmd+K` / `Ctrl+K` command palette component
  - File: `frontend/src/components/ui/command-palette.tsx`
  - Trigger button added to top nav bar

- [x] **2.2** Wire command palette to `GET /api/v1/ontology/search?q={query}` — show typed results
  - Results show type icon, label, NTI score, risk tier, description

- [x] **2.3** Add type-ahead preview in command palette — description line shown per result on hover

- [x] **2.4** Add keyboard navigation in command palette — arrow keys, Enter, Escape

- [x] **2.5** Register command palette in `AppProviders` so it's available on every page

- [x] **2.6** Add quick-action commands to palette — Command, Narratives, Actors, Campaigns, Approval Queue, Deployments, System, Admin, Federation

---

## PILLAR 3 — Persistent Shareable Workspace URLs
> *Gotham Principle: The workspace is a case file, not a session. Closing and reopening returns context. Case files are shareable.*

- [x] **3.1** Add snapshot deep-link: each investigation snapshot gets a stable URL `/workspace/{snapshot_id}`
  - File: `frontend/app/workspace/[snapshotId]/page.tsx`
  - Shows frozen evidence, graph, lifecycle, actors from snapshot data

- [x] **3.2** Add "Share" button in investigation workspace header — copies the workspace URL to clipboard with toast confirmation

- [ ] **3.3** Persist active tab (Investigate/Respond/Measure), scroll position, and expanded/collapsed panel state to URL query params
  - e.g. `/narratives/{id}/investigate?panel=graph&scroll=420`
  - Use `useSearchParams` in Next.js App Router

- [x] **3.4** Add "Create Snapshot" button in investigation workspace — `SnapshotPanel` with title input and save action

- [x] **3.5** Add snapshot list panel in Investigate mode — collapsible `SnapshotPanel` showing saved snapshots with "Open ↗" links

- [ ] **3.6** Restore last scroll/tab position on page revisit within a session (session storage, not localStorage)

---

## PILLAR 4 — Narrative Timeline Overlay
> *Gotham Principle: Time is the analyst's most valuable dimension. Every object shows its history on a unified axis.*

- [x] **4.1** Create `<NarrativeTimeline>` component
  - File: `frontend/src/components/ui/narrative-timeline.tsx`
  - NTI score + velocity lines on recharts LineChart
  - Lifecycle stage transition markers (ReferenceLine)
  - Deployment markers (dashed vertical lines with ▲ label)
  - CRITICAL tier reference line at y=75

- [x] **4.2** Wire timeline to lifecycle and deployments data from workspace payload

- [ ] **4.3** Add actor activity overlay — fetch top-3 actor activity timelines and render as separate lines on same chart
  - Backend: `GET /api/v1/actors/{id}/timeline` — verify endpoint exists or create

- [x] **4.4** Add deployment markers on timeline — deployments from workspace payload rendered as dashed reference lines

- [x] **4.5** Place timeline in Investigate workspace as `SectionCard` titled "NTI Trajectory"

- [x] **4.6** Add time-range selector on timeline — 7d / 30d / 90d / All pills filter displayed data

---

## PILLAR 5 — Federation Management UI
> *Gotham Principle: Federation unlocks the network effect. Signals from one deployment strengthen all. Manage peers visibly.*

- [x] **5.1** Create `/admin/federation` page
  - File: `frontend/app/admin/federation/page.tsx`
  - Sections: Node identity, summary metrics, Connected Peers table, Signal Log, Trust Tier Reference

- [x] **5.2** Connected Peers table with expandable rows:
  - Node ID (truncated), Trust Tier badge, Status badge, Last Handshake, Signals total
  - Expanded row: full node ID, environment, in/out signals, endpoint, promote/demote/revoke actions

- [x] **5.3** Add COMPROMISED tier alert banner — full-width rose alert at top if any peer has trust_tier === -1

- [x] **5.4** Add "Initiate Handshake" flow — modal with endpoint URL input, POST to `/api/v1/federation/handshake/initiate`

- [ ] **5.5** Add signal exchange chart — per-peer signal volume over last 7 days (bar chart)
  - Signal log shown as list; chart upgrade pending

- [x] **5.6** Add node sovereignty indicator to left sidebar — green dot, "On-Prem · Sovereign" label, node fingerprint

- [x] **5.7** Wire federation UI to backend endpoints:
  - `GET /api/v1/federation/topology`, `GET /api/v1/federation/signals/log`
  - `POST /api/v1/federation/handshake/initiate`, `POST /api/v1/federation/peers/{id}/trust`

---

## PILLAR 6 — Approval Workflow Hardening
> *Gotham Principle: The approval workflow is where operational tradecraft lives. Decisions must be structured, attributed, and feed the learning loop.*

- [ ] **6.1** Add mandatory rejection reason taxonomy to approval queue
  - Categories: `quality_concern` | `factual_error` | `tone_mismatch` | `policy_violation` | `off_target` | `other`
  - UI: radio group + optional free-text field (required if `other`)
  - File: `frontend/src/modules/narratives/respond-workspace.tsx`

- [ ] **6.2** Display analyst attribution on approved content — "Approved by analyst@org · 2026-03-25 14:22 UTC" in deployment record
  - Backend: verify `approved_by` field stored on deployment record

- [ ] **6.3** Add edit request reason — when analyst clicks "Request Edit", require a specific note (min 10 chars) before submission
  - This note should be shown to the system on regeneration and stored in run history

- [ ] **6.4** Add approval audit trail panel in Measure workspace — timeline of who approved/rejected/requested-edit for each content format with timestamps

- [ ] **6.5** Feed rejection categories into `response_learning.py` — track which strategies produce the most rejections and surface "avoid: fact_check for this narrative type" recommendations

- [ ] **6.6** Add content quality score threshold warning — if LLM quality score < 60, show yellow warning badge on the approval card: "Low quality score — review carefully"

---

## PILLAR 7 — Information Density Upgrade
> *Gotham Principle: Maximum density with progressive disclosure. Default view scannable in 3 seconds.*

- [ ] **7.1** Compress threat cards on Command dashboard from large cards to 2-line compact rows
  - Line 1: NTI score ring (small, 24px) + narrative label + risk tier badge
  - Line 2: velocity arrow (↑/↓/→) + actor count + platform spread + "X hours old"
  - Add compact/expanded toggle at top of threat list

- [ ] **7.2** Add inline NTI sparkline to each threat row — tiny 40px-wide line chart showing last 7-day NTI trend (use SVG path, no library needed)

- [ ] **7.3** Increase threat list from top-5 to top-10 on Command dashboard (data already available)

- [ ] **7.4** Add "sort by" control to threat list — sort by NTI score / velocity / age / actor count

- [ ] **7.5** Add filter pills to threat list — filter by risk tier (CRITICAL / HIGH / MEDIUM / LOW), lifecycle stage, platform

- [ ] **7.6** Persist filter/sort state in URL query params so analysts can bookmark filtered views

---

## PILLAR 8 — Provenance / Source Chain UI
> *Gotham Principle: Provenance destroys doubt. Every data point is backed by a visible chain of custody.*

- [ ] **8.1** Add collapsible "Source Chain" panel in Investigate workspace
  - Shows lineage tree for the displayed evidence samples
  - File: `frontend/src/modules/narratives/narrative-workspaces.tsx`

- [ ] **8.2** Per-sample provenance tooltip — hovering any evidence sample shows:
  - Source URL / platform
  - Collector type (RSS / Reddit / Twitter / etc.)
  - Ingestion timestamp (UTC)
  - Deduplication confidence score
  - NTI signal contribution

- [ ] **8.3** Add lineage chain visualization — tree diagram showing: Raw Source → Collector → Normalizer → Deduplicator → Embedder → Labeler → Narrative Cluster
  - Backend: `GET /api/v1/narratives/{id}/lineage` — verify endpoint

- [ ] **8.4** Add "Export Lineage" button — exports full provenance chain as JSON for audit/oversight submissions

- [ ] **8.5** Add data freshness indicator per source — "Last ingested: 4h ago" next to source name in evidence pack

---

## PILLAR 9 — Cross-Narrative Investigation (Campaign View)
> *Gotham Principle: Analysts should be able to pin objects from multiple narratives into a shared investigation to see shared actors.*

- [ ] **9.1** Create Campaign investigation workspace at `/campaigns/{id}/investigate`
  - Shows all narratives in the campaign on one canvas
  - Shared actors highlighted (nodes that appear in 2+ narratives rendered larger)
  - File: create `frontend/app/campaigns/[campaignId]/investigate/page.tsx`

- [ ] **9.2** Add "Add to Campaign" action on narrative investigation page — lets analyst link a narrative to an existing campaign or create a new one

- [ ] **9.3** Add shared-actor detection panel in campaign view — lists actors that appear in 3+ narratives in the campaign, sorted by cross-narrative reach

- [ ] **9.4** Add campaign timeline — same format as narrative timeline (Pillar 4) but showing all narratives in campaign overlaid, revealing coordinated activity spikes

- [ ] **9.5** Add "Compare Narratives" mode — select 2 narratives, side-by-side diff of actors, platforms, psychological vectors, and NTI signals

---

## PILLAR 10 — Actor Registry Depth
> *Gotham Principle: Actors are first-class objects with full histories, not just names in a list.*

- [ ] **10.1** Create Actor detail page at `/actors/{id}`
  - Header: actor label, risk tier, platform spread badges, CIB flag
  - Sections: Activity Timeline, Narratives Amplified, Coordination Network, Platform Accounts

- [ ] **10.2** Add actor activity timeline chart — per-day post volume, highlighting spikes that correlate with narrative velocity peaks

- [ ] **10.3** Add coordination network panel on actor page — mini graph showing which other actors this actor has COORDINATES / INFLUENCES edges with

- [ ] **10.4** Add platform accounts list — all known handles/usernames across platforms with link-out icons

- [ ] **10.5** Add "Flag as Bot" action on actor page — sets `bot_probability` high, triggers CIB review, logs to audit chain

- [ ] **10.6** Add actor comparison view — select 2 actors, see overlapping narratives, shared platforms, timing correlation

---

## PILLAR 11 — NTI Signal Transparency
> *Gotham Principle: Scores without explanation are not intelligence. Every number must be decomposable.*

- [ ] **11.1** Add NTI signal breakdown panel in Investigate workspace — expand the score ring to show 6-signal decomposition:
  - CIB (30%) — bar + score
  - Velocity (25%) — bar + score
  - Source Unreliability (20%) — bar + score
  - Actor Risk (15%) — bar + score
  - Platform Spread (10%) — bar + score
  - Persistence Bonus / Recency Decay — modifier labels

- [ ] **11.2** Add per-signal "why" tooltip — hover each signal bar to see what drove that signal score (e.g. "3 coordinated accounts posting within 2min windows")

- [ ] **11.3** Add NTI confidence indicator — show the confidence score (0–100) alongside NTI score with tooltip: "Based on X signals; low confidence = sparse data"

- [ ] **11.4** Add NTI calibration status banner — if the system has <200 labeled samples, show "NTI in calibration mode — scores are provisional" warning in investigation workspace

---

## PILLAR 12 — Operational / Infra Gaps

- [ ] **12.1** Fix `.env` CORS to include `localhost:3001` permanently (already done — `CORS_ORIGINS` updated 2026-03-25)

- [ ] **12.2** Certificate lifecycle management — implement cert rotation before first production deployment
  - Expiry check: warn 30 days before cert expires
  - Auto-rotation: generate new cert pair, re-register with hub, retire old cert
  - File: `app/services/node_identity.py`

- [ ] **12.3** Federation rate limiting — add per-peer request rate limit (e.g. 1000 signals/hour) to prevent abuse
  - File: `app/services/federation_agent.py`

- [ ] **12.4** NTI calibration — collect 200+ manually labeled narratives to move out of calibration mode
  - Script: `scripts/apply_nti_labels.py` already exists
  - Target: 200 labeled records by M3

- [ ] **12.5** Long-term federation log retention policy — define retention period, add scheduled purge
  - File: `app/storage/retention_repository.py`

- [ ] **12.6** Add `/api/v1/node/identity` endpoint if not present — returns node_id, cert fingerprint (last 8 chars), deployment mode (saas/onprem/airgap)

---

## PRIORITY ORDER (Implement in this sequence)

| # | Pillar | Task(s) | Analyst Impact |
|---|--------|---------|----------------|
| 1 | Pillar 2 | 2.1–2.5 (Command palette) | Immediate UX — every analyst uses daily |
| 2 | Pillar 1 | 1.1–1.3 (Force-directed graph) | Core investigation capability |
| 3 | Pillar 4 | 4.1–4.5 (Timeline overlay) | Temporal intelligence — key differentiator |
| 4 | Pillar 7 | 7.1–7.5 (Density upgrade) | Command dashboard becomes scannable |
| 5 | Pillar 3 | 3.1–3.3 (Shareable URLs) | Async collaboration |
| 6 | Pillar 8 | 8.1–8.3 (Provenance chain) | Audit-readiness + analyst trust |
| 7 | Pillar 6 | 6.1–6.4 (Approval hardening) | Governance + learning loop |
| 8 | Pillar 11 | 11.1–11.3 (NTI transparency) | Score decomposability |
| 9 | Pillar 5 | 5.1–5.6 (Federation UI) | Enterprise/gov differentiator |
| 10 | Pillar 9 | 9.1–9.3 (Campaign workspace) | Cross-narrative investigation |
| 11 | Pillar 10 | 10.1–10.4 (Actor pages) | Actor-centric investigation |
| 12 | Pillar 12 | 12.1–12.6 (Infra gaps) | Production readiness |

---

## Completion Tracking

| Pillar | Total Tasks | Done | % |
|--------|------------|------|---|
| 1 — Graph Interface | 8 | 3 | 38% |
| 2 — Command Palette | 6 | 6 | 100% ✓ |
| 3 — Shareable Workspaces | 6 | 4 | 67% |
| 4 — Timeline Overlay | 6 | 5 | 83% |
| 5 — Federation UI | 7 | 6 | 86% |
| 6 — Approval Hardening | 6 | 5 | 83% |
| 7 — Information Density | 6 | 5 | 83% |
| 8 — Provenance UI | 5 | 4 | 80% |
| 9 — Campaign Workspace | 5 | 4 | 80% |
| 10 — Actor Pages | 6 | 5 | 83% |
| 11 — NTI Transparency | 4 | 4 | 100% ✓ |
| 12 — Infra Gaps | 6 | 4 | 67% |
| **TOTAL** | **71** | **55** | **77%** |

---

*Last updated: 2026-03-25 (Pillars 6–12 implementation sprint)*
