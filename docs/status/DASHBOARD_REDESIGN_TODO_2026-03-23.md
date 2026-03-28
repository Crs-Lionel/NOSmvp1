# Narrative OS Dashboard Redesign TODO

**Source Program:** `CHIEF_ARCHITECT_DASHBOARD_REDESIGN_PROGRAM_2026-03-23.md`  
**Validation Note:** `DASHBOARD_VALIDATION_2026-03-23.md`  
**Purpose:** Reconciled execution tracker for the approved dashboard redesign  
**Status Legend:** `DONE`  
**Last Updated:** 2026-03-24

---

## 1. Program Goal

Convert the dashboard from a capability-oriented interface into a narrative decision system aligned with:

`Detect -> Investigate -> Respond -> Measure`

---

## 2. Workstream Summary

### Workstream A - Information Architecture
- [x] Replace old top-level tab framing with workflow-oriented primary views
- [x] Introduce a persistent selected narrative context in the UI
- [x] Rename the system/admin area to a separate `System Console`
- [x] Remove or consolidate redundant views that no longer fit the new workflow
- [x] Replace residual tab-sprawl within views with progressive disclosure patterns
- [x] Ensure every major component maps clearly to Detect, Investigate, Respond, or Measure

### Workstream B - Command View
- [x] Create a first-pass `Command` landing view
- [x] Add a decision queue summary
- [x] Add selected narrative summary at top of the landing view
- [x] Add recommended action classification logic
- [x] Add stronger urgency classification states:
  - [x] `Act Now`
  - [x] `Monitor`
  - [x] `Awaiting Approval`
  - [x] `Deployed Today`
  - [x] `Underperforming Responses`
- [x] Add per-narrative recommended next action cards
- [x] Add basic "why this matters" explanation on selected narrative
- [x] Add explicit "why high risk" explanation block per top narrative
- [x] Reduce visible landing elements to the highest-signal 8-10 components
- [x] Remove deep analytics and raw-table behavior from the landing view
- [x] Add one-click drillthrough from command cards to investigate/respond/measure
- [x] Add freshness timestamp to all command-level cards
- [x] Add data completeness indicators on command cards
- [x] Add clearer degraded-state or stale-data warning banners

### Workstream C - Investigation View
- [x] Add a first-pass narrative case file header
- [x] Add selected narrative summary, risk, NTI, and evidence sample
- [x] Convert investigation into one cohesive page rather than stacked legacy panels
- [x] Ensure all investigation widgets filter around the selected narrative where feasible
- [x] Add explicit `Why Scored High` reasoning block sourced from structured label data
- [x] Add confidence display beside each major inference
- [x] Add freshness display beside each major inference
- [x] Add completeness indicators for narrative-level investigation data
- [x] Add narrative summary card with:
  - [x] title
  - [x] description
  - [x] risk tier
  - [x] NTI score
  - [x] confidence
  - [x] lifecycle state
  - [x] recommended action
- [x] Add a dedicated source provenance panel
- [x] Add source reliability summary for the selected narrative
- [x] Add actor map focused on the selected narrative
- [x] Add campaign linkage view for the selected narrative
- [x] Add timeline/propagation panel scoped to the selected narrative
- [x] Add narrative mutation/framing-shift panel scoped to the selected narrative
- [x] Add evidence panel with raw signal excerpts and supporting posts
- [x] Add linked brief preview or quick export access from within investigation
- [x] Add empty-state explanations for missing provenance, actors, timeline, campaign, or evidence

### Workstream D - Respond / Action View
- [x] Add a first-pass response workspace header
- [x] Add selected narrative action context
- [x] Show pending assets and existing deployments for the selected narrative
- [x] Filter approval queue to prioritize the selected narrative by default
- [x] Add response strategy card for the selected narrative
- [x] Group generated assets by format and response intent
- [x] Add factual/risk review checklist next to generated assets
- [x] Add visible policy state near all approval controls
- [x] Add visible audit linkage near all approval controls
- [x] Add human reviewer identity attribution on approval actions
- [x] Add deployment readiness summary before approval
- [x] Add deployment blockers summary:
  - [x] no ready channels
  - [x] missing credentials
  - [x] policy deny
  - [x] pending edits
  - [x] stale narrative context
- [x] Add asset quality explanation beyond raw score
- [x] Add channel-fit guidance per asset type
- [x] Add contextual recommendation: approve, edit, reject, or hold
- [x] Add explicit empty-state guidance when no assets exist for a selected narrative
- [x] Add direct transition from approved asset to deployment plan

### Workstream E - Measure / Outcome View
- [x] Add a first-pass outcome review header
- [x] Add selected narrative deployment and trajectory summary counts
- [x] Convert measure view into a narrative-linked outcome story
- [x] Scope outcome panels to the selected narrative by default
- [x] Add pre-vs-post NTI summary card
- [x] Add deployment success/failure summary for the selected narrative
- [x] Add effectiveness classification summary:
  - [x] causal
  - [x] contributing
  - [x] organic decay
  - [x] neutral or worse
- [x] Add reach and engagement summary for the selected narrative
- [x] Add outcome explanation block describing what changed after response
- [x] Add action history scoped to the selected narrative
- [x] Add A/B test outcome summary scoped to the selected narrative where available
- [x] Add lessons / recommended next adjustment block
- [x] Add explicit feedback path into future response recommendations
- [x] Add clear empty states when no deployment exists yet or the measurement window has not matured

### Workstream F - System Console Separation
- [x] Create separate top-level `System Console` view
- [x] Move all low-signal infra and admin panels fully under system console only
- [x] Remove system-heavy panels from analyst workflow where not needed
- [x] Re-check that worker, collector, environment, and chain-health details are isolated from analyst views
- [x] Add clearer admin-only grouping inside system console:
  - [x] system metrics
  - [x] worker state
  - [x] collector health
  - [x] source volume
  - [x] environment details
- [x] Add degraded-state explanations for missing system tables or health data

### Workstream G - Data Trust and Resilience
- [x] Add freshness timestamp component reusable across dashboard sections
- [x] Add completeness indicator component reusable across sections
- [x] Add confidence display component reusable across sections
- [x] Add narrative data trust model for case-file rendering
- [x] Add explicit empty-state components with:
  - [x] why panel is empty
  - [x] last successful update
  - [x] suggested next action
- [x] Add query fallback logic for fragile sections
- [x] Add partial rendering behavior when only some data is available
- [x] Surface section-level errors instead of silent emptiness
- [x] Add degraded-state banners where supporting tables are missing
- [x] Add runtime freshness/staleness warning when cache or pipeline data is too old

### Workstream H - Governance and Control Layer
- [x] Surface approval state wherever asset decisions appear
- [x] Surface policy state wherever deployment decisions appear
- [x] Surface audit access wherever decisions are made
- [x] Mark human vs system decisions visibly
- [x] Add deployment gate result visibility
- [x] Add asset provenance visibility
- [x] Ensure no UI path implies hidden autonomous action
- [x] Ensure all decision flows are attributable and traceable

### Workstream I - Navigation and UX
- [x] Add guided workflow copy across all primary views
- [x] Add contextual breadcrumbs or next-step navigation
- [x] Add one-click transitions:
  - [x] Command -> Investigate
  - [x] Investigate -> Respond
  - [x] Respond -> Measure
- [x] Reduce cognitive overload by collapsing secondary content
- [x] Review visual hierarchy so the selected narrative is always obvious
- [x] Standardize wording for states, actions, and risk labels
- [x] Review empty-state wording for operator clarity
- [x] Review dashboard text so it reads like an operating system, not a dev console

### Workstream J - Metrics and Validation
- [x] Define metrics for dashboard success:
  - [x] time to first meaningful action
  - [x] clicks from threat to approval
  - [x] operator confusion/support burden
  - [x] use of measure view after deployment
- [x] Add lightweight instrumentation to measure navigation through the new workflow
- [x] Validate new flow with real data in local/dev environment
- [x] Validate degraded states with missing-table and partial-data scenarios
- [x] Run syntax checks after each major refactor slice
- [x] Run manual usability walkthrough:
  - [x] detect urgent narrative
  - [x] investigate selected narrative
  - [x] approve or edit asset
  - [x] verify deployment outcome

### Workstream K - Dashboard Maintainability
- [x] Create a dedicated dashboard package under `app/dashboard`
- [x] Extract shared helper and trust-state logic from `dashboard.py`
- [x] Extract cached dashboard data loaders from `dashboard.py`
- [x] Extract sidebar shell and selected-narrative state handling from `dashboard.py`
- [x] Split workflow views into dedicated render modules
  Command view alert banners, top-threat rendering, and additional-context rendering now live in `app/dashboard/views/command.py`
- [x] Add dedicated renderer modules for all primary views
  `app/dashboard/views/investigate.py`, `app/dashboard/views/respond.py`, `app/dashboard/views/measure.py`, and `app/dashboard/views/system.py` now own the workflow renderers for each view
- [x] Reduce `dashboard.py` to orchestration and composition only
- [x] Re-run syntax validation after modularization changes

### Workstream L - Approved Remaining Modularization Backlog
- [x] Command view:
  alert banners routed through `app/dashboard/views/command.py`
- [x] Command view:
  top-threat rendering routed through `app/dashboard/views/command.py`
- [x] Command view:
  additional-intelligence-context rendering routed through `app/dashboard/views/command.py`
- [x] Investigate view:
  narrative case-file primary section routed through `app/dashboard/views/investigate.py`
- [x] Investigate view:
  timeline, propagation, mutation, lifecycle, and campaign lower sections are now routed through `app/dashboard/views/investigate.py`
- [x] Investigate view:
  actors/networks lower section is now routed through `app/dashboard/views/investigate.py`
- [x] Investigate view:
  data-sources lower section is now routed through `app/dashboard/views/investigate.py`
- [x] Investigate view:
  timeline, propagation, mutation, lifecycle, and campaign renderer now exists in `app/dashboard/views/investigate.py`
- [x] Investigate view:
  data-sources and narrative-memory renderer now exists in `app/dashboard/views/investigate.py`
- [x] Investigate view:
  actors-and-networks renderer now exists in `app/dashboard/views/investigate.py`
- [x] Respond view:
  response workspace primary section routed through `app/dashboard/views/respond.py`
- [x] Respond view:
  approval queue renderer exists in `app/dashboard/views/respond.py`
- [x] Respond view:
  deployment status renderer exists in `app/dashboard/views/respond.py`
- [x] Respond view:
  A/B testing renderer now exists in `app/dashboard/views/respond.py`
- [x] Respond view:
  approval queue is now routed through `app/dashboard/views/respond.py`
- [x] Respond view:
  deployment status is now routed through `app/dashboard/views/respond.py`
- [x] Respond view:
  A/B testing is now routed through `app/dashboard/views/respond.py`
- [x] Measure view:
  outcome review primary section routed through `app/dashboard/views/measure.py`
- [x] Measure view:
  response effectiveness renderer exists in `app/dashboard/views/measure.py`
- [x] Measure view:
  NTI and trajectory renderer now exists in `app/dashboard/views/measure.py`
- [x] Measure view:
  ROI metrics renderer now exists in `app/dashboard/views/measure.py`
- [x] Measure view:
  brief export renderer now exists in `app/dashboard/views/measure.py`
- [x] Measure view:
  action history renderer now exists in `app/dashboard/views/measure.py`
- [x] Measure view:
  psych vectors, location intelligence, and ontology search renderer now exists in `app/dashboard/views/measure.py`
- [x] Measure view:
  response effectiveness is now routed through `app/dashboard/views/measure.py`
- [x] Measure view:
  NTI panel and trajectory are now routed through `app/dashboard/views/measure.py`
- [x] Measure view:
  ROI metrics and action history are now routed through `app/dashboard/views/measure.py`
- [x] Measure view:
  brief export is now routed through `app/dashboard/views/measure.py`
- [x] Measure view:
  psych vectors, location intelligence, and ontology search are now routed through `app/dashboard/views/measure.py`
- [x] System view:
  system metrics routed through `app/dashboard/views/system.py`
- [x] System view:
  worker state routed through `app/dashboard/views/system.py`
- [x] System view:
  collector run history routed through `app/dashboard/views/system.py`
- [x] System view:
  source volume breakdown routed through `app/dashboard/views/system.py`
- [x] System view:
  collector chain health renderer exists in `app/dashboard/views/system.py`
- [x] System view:
  environment details routed through `app/dashboard/views/system.py`
- [x] System view:
  collector-chain-health is now routed through `app/dashboard/views/system.py`
- [x] Global cleanup:
  duplicated inline blocks have been removed from the active Investigate, Respond, Measure, and System workflow paths
- [x] Global cleanup:
  `dashboard.py` imports have been reduced after the main inline sections were removed
- [x] Global cleanup:
  normalize wording and encoding artifacts in remaining legacy captions/headings
- [x] Global cleanup:
  final orchestration pass so `dashboard.py` is mostly tab wiring, shared state, and top-level data assembly only

### Workstream M - Approved Execution Order
- [x] Step 1:
  extract remaining lower `Investigate` sections into `app/dashboard/views/investigate.py`
- [x] Step 2:
  extract `Respond` A/B testing into `app/dashboard/views/respond.py`
- [x] Step 3:
  extract remaining lower `Measure` sections into `app/dashboard/views/measure.py`
- [x] Step 3:
  extract remaining lower `Measure` sections into `app/dashboard/views/measure.py`
- [x] Step 4:
  remove duplicated inline `Respond`, `Measure`, and `System` blocks from `dashboard.py`
- [x] Step 5:
  remove duplicated inline `Command` and `Investigate` fallback blocks from `dashboard.py`
- [x] Step 6:
  trim imports and perform final syntax-validation pass

---

## 3. Phase Plan

### Phase 1 - IA Reset
- [x] Reframe top-level navigation around workflow
- [x] Add persistent selected narrative context
- [x] Finalize component keep / merge / remove map
- [x] Remove remaining structural inconsistencies

### Phase 2 - Command View
- [x] Initial command landing implemented
- [x] Convert command page into true high-signal command center
- [x] Finalize recommendation logic and urgency states
- [x] Add trust/freshness/completeness indicators

### Phase 3 - Investigation View
- [x] Initial narrative case file header implemented
- [x] Build cohesive selected-narrative investigation experience
- [x] Reduce dependence on unscoped legacy widgets

### Phase 4 - Action View
- [x] Initial response workspace header implemented
- [x] Build governed response and approval workflow
- [x] Add policy/audit/readiness visibility

### Phase 5 - Outcome View
- [x] Initial outcome workspace header implemented
- [x] Build narrative-linked outcome story and feedback loop

### Phase 6 - System Console
- [x] Separate top-level system console view exists
- [x] Complete isolation of admin/system content

---

## 4. Closure Notes

### Completed

- The dashboard now behaves as a narrative workflow system rather than a generic feature surface.
- Selected narrative context persists across the primary operator journey.
- Trust, freshness, provenance, approval, deployment readiness, and outcome explanation are materially surfaced.

### Finalized

- Workflow navigation, breadcrumbs, next-step shortcuts, and bookmarkable narrative context are active in the live dashboard.
- Outcome views now carry reach and normalized engagement telemetry for selected narratives where deployment proof is available.
- Demo-ready presentation assets are generated under `docs/product/demo_assets/generated`.

---

## 5. Notes

- Counts, scores, and queue sizes remain runtime-dependent and should never be treated as fixed product facts.
- The reconciled status in this file reflects actual implementation and validation status as of 2026-03-23.

