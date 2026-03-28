# Narrative OS (NOS) - Dashboard Redesign Program

**From:** Chief Architecture  
**To:** Product, Engineering, Design  
**Purpose:** Convert the current dashboard into a decision-centric operating system aligned with NOS principles  
**Date:** 2026-03-23  
**Classification:** Internal / Program Directive

---

## 1. Executive Summary

The current dashboard reflects **system capability**, not **operational clarity**.

The underlying platform is already materially capable:

- event and source collection are active,
- narratives are being generated,
- NTI scoring exists,
- response assets are being created,
- deployment pathways exist,
- and post-action measurement has begun.

Observed runtime snapshot at time of architectural review:

- `narrative_events`: 5,767
- `generated_narratives`: 22
- `content_formats`: 196
- `response_deployments`: 22
- `nti_scores`: 58

These values are dynamic and environment-dependent. They are included only to show that the active system already contains non-trivial operational data.

This confirms the central issue is **not absence of data**. The issue is that the interface does not convert available system state into operator decisions.

The dashboard today behaves as a broad feature surface with many panels, tabs, and partial analysis views. It does not yet behave as a coherent narrative operations console. As a result, the user must infer workflow for themselves:

- what matters,
- why it matters,
- what action is recommended,
- and whether prior action worked.

That is unacceptable for a serious intelligence and response platform.

The redesign program therefore has one objective:

> Transform the dashboard from a capability display into a unified narrative decision cockpit.

---

## 2. Architectural Determination

The dashboard must be treated as a **mission operating surface**, not a generic analytics layer.

It is not sufficient for the dashboard to expose data, charts, and controls. It must guide analysts and operators through an intentional flow that mirrors the core system mission.

The correct model is:

> **Detect -> Investigate -> Respond -> Measure**

This flow is already implicit in the backend architecture. The redesign effort will make it explicit in the user experience.

---

## 3. Core Problem Statement

The current dashboard is:

- module-driven,
- tab-heavy,
- query-fragmented,
- mixed between analyst and system concerns,
- inconsistent in empty-state behavior,
- and insufficiently explicit about trust, confidence, and next action.

The result is that the operator must do too much cognitive integration manually:

- discover the most important narrative,
- interpret disconnected metrics and visualizations,
- decide whether action is warranted,
- find the response workflow,
- and later piece together whether the intervention worked.

The dashboard is therefore **informative but not operationally directive**.

---

## 4. Design Principle (Locked)

The dashboard will operate as a:

> **Narrative Decision System**

It will not be treated primarily as:

- a generic dashboard,
- an engineering console,
- a monitoring board,
- or a visualization sandbox.

Those capabilities may exist, but they are not the primary user contract.

---

## 5. Required Mental Model

All UI, page hierarchy, and major interactions must map to this mission flow:

1. **Detect**
2. **Investigate**
3. **Respond**
4. **Measure**

If a component does not clearly support one of those four stages, it should either:

- be removed,
- be moved to a system/admin console,
- or be hidden behind progressive disclosure.

---

## 6. Current-State Assessment

### What is working

- Broad platform capability is present.
- The dashboard already surfaces intelligence, response, measurement, and operations data.
- Approval queue and deployment status concepts exist.
- Brief export and effectiveness concepts exist.
- The backend already contains enough live operational data to support a guided user flow, with actual counts varying over time by environment and runtime state.

### What is not working

- There is no true landing experience optimized for operator decisions.
- The information hierarchy is weak.
- Narrative-centric investigation is fragmented across many panels.
- Response action is not framed as a controlled workflow.
- Outcome tracking exists, but it does not feel causally connected to the original action.
- System/admin material is mixed into analyst-facing views.
- Some panels fail silently or appear empty without explaining why.

### Operational risk observed

One immediate example is that current data is present, but some health history is incomplete or fragile. In the working environment, `collector_run_history` was not available in the active database, which means certain operational panels may appear partially empty or misleading. This is exactly the kind of condition the redesigned dashboard must surface clearly rather than silently.

---

## 7. Target Information Architecture

The new dashboard will have **four primary operating views only**.

These are the primary product views. Additional system and administrative views may exist, but they will not define the main user experience.

---

## 7.1 Command View

### Purpose

Immediate situational awareness and direction.

### Required user outcome

Within 30 seconds, the operator must understand:

- what needs attention now,
- why it matters,
- and what the next action should be.

### Required components

- Top Narratives ranked by urgency
- `Act Now / Monitor / Awaiting Approval / Underperforming` classification
- Recommended Next Action for each priority narrative
- Why This Is High Risk explanation block
- Minimal pipeline health summary
- Pending approvals summary
- Deployment alerts
- Recent effectiveness snapshot

### Constraints

- No dense raw tables on landing
- No deep technical metrics
- No more than 8-10 primary visual elements
- Every card must support decision-making

### Architectural note

This is the replacement for the current diffuse first impression. It is the command bridge of the system.

---

## 7.2 Investigation View

### Purpose

Deep understanding of a single selected narrative.

### Core rule

Everything on this page revolves around **one narrative context**.

### Required components

- Narrative Summary
- NTI score, tier, confidence, and freshness
- Why Scored High explanation
- Source provenance and reliability
- Timeline / propagation view
- Actor map and campaign relationships
- Mutation / framing shifts
- Evidence panel with underlying signals
- Linked briefs and exports

### Requirements

- persistent `selected_narrative` context,
- one cohesive page,
- no unrelated widgets,
- confidence and evidence visible near every major claim.

### Architectural note

This page converts intelligence from "charts about the system" into "a case file about this narrative."

---

## 7.3 Action View

### Purpose

Controlled decision-making and execution.

### Required components

- Recommended response strategy
- Generated assets grouped by format
- Fact/risk validation layer
- Approval controls
- Policy state
- Audit visibility
- Channel readiness
- Deployment plan and deployment blockers

### Requirements

- no action without visible context,
- no deployment without readiness validation,
- no approval without attributable reviewer state,
- no hidden auto-actions.

### Architectural note

This page must feel like a governed release workflow, not a content gallery.

---

## 7.4 Outcome View

### Purpose

Close the loop between action and measurable effect.

### Required components

- Pre vs post NTI comparison
- Reach and engagement outcomes
- Deployment success and failure details
- Effectiveness classification
- Narrative trajectory after response
- Lessons / recommended next adjustment
- A/B outcome comparison where applicable

### Requirements

- direct linkage to the originating narrative and action,
- explicit causal framing where possible,
- visible feedback into future response decisions.

### Architectural note

This is where the system proves it is an operating platform rather than a publishing system.

---

## 8. Structural Changes (Mandatory)

### 8.1 Narrative as the core object

All primary workflows must anchor on `Narrative ID`.

Required:

- global `selected_narrative` state,
- persistent narrative context across views,
- direct drilldown from Command -> Investigation -> Action -> Outcome.

### 8.2 Replace tab sprawl with guided workflow

The current interface exposes too many peer-level tabs. The redesign should replace this with:

- primary workflow navigation,
- contextual transitions,
- and progressive disclosure for secondary detail.

### 8.3 Separate analyst and system concerns

Two layers must exist:

| Layer | Purpose |
|---|---|
| Analyst Console | Detect, investigate, respond, measure |
| System Console | Health, collectors, workers, infra, debugging |

System metrics must not dominate the analyst operating experience.

### 8.4 Move low-signal technical widgets out of the main flow

The following belong in the System Console unless directly relevant to analyst action:

- worker lease details,
- chain status internals,
- raw collector failures,
- environment details,
- low-level health telemetry.

---

## 9. Data Product Enhancements

### 9.1 Required summary states

The dashboard must surface a stable set of user-meaningful states:

- Act Now
- Monitor
- Awaiting Approval
- Deployed Today
- Underperforming Responses

These states should be visible on the landing view and usable as filters throughout the workflow.

### 9.2 Trust indicators on all major panels

Every major intelligence panel must show:

- freshness timestamp,
- confidence score or confidence band,
- and data completeness indicator.

### 9.3 Explicit empty states

If no data exists, the UI must explain:

- why the panel is empty,
- when the last successful update occurred,
- and what the user should do next.

Example:

`No deployment effectiveness data yet. No approved deployments have completed the post-action measurement window.`

### 9.4 Query resilience and graceful degradation

Current failure modes suggest some complex queries may resolve to empty or partial output without sufficient explanation.

Required:

- fallback query paths,
- partial rendering when complete datasets are unavailable,
- visible error or degraded-state banners,
- and section-level diagnostics for data retrieval problems.

### 9.5 Narrative explanation products

The dashboard should promote the following explanation objects to first-class UI elements:

- Why This Is High Risk
- Why The System Recommends Action
- What Evidence Supports This
- What Changed After Response

These explanation objects matter more than additional charts.

---

## 10. Governance and Control Layer

Governance must be visible across the full operator experience.

### Must appear where relevant

- approval state,
- policy state,
- audit access,
- human vs system decision markers,
- deployment gate result,
- and asset provenance.

### Enforcement principles

- no hidden autonomous publishing,
- no untraceable decision state,
- no response without attributable reviewer identity,
- no score presented without path to explanation.

This is critical for enterprise trust, public-sector suitability, and serious operations.

---

## 11. UX Principles (Non-Negotiable)

1. **Clarity over density**
2. **Action over exploration**
3. **Context over components**
4. **Speed over completeness**
5. **Explainability by default**
6. **Human control over automation**
7. **Graceful degradation over silent emptiness**

These principles override local design preferences.

---

## 12. Proposed Delivery Scope

### In scope

- information architecture reset,
- new command landing,
- narrative-centric investigation flow,
- governed action workflow,
- outcome/effectiveness loop,
- analyst vs system console split,
- and explicit trust/empty-state/error handling.

### Out of scope for first redesign wave

- full visual design-system rebuild,
- mobile-first optimization beyond baseline responsiveness,
- custom graph engine replacement,
- and major backend model re-architecture unrelated to dashboard flow.

The first mission is clarity and control, not visual polish for its own sake.

---

## 13. Execution Plan

### Phase 1 - Information Architecture Reset
**Target:** Week 1

- finalize the 4-view model,
- map every current panel to: keep / move / merge / remove,
- define `selected_narrative` global state,
- define navigation model,
- define analyst vs system console split.

**Deliverables**

- IA map
- screen inventory disposition
- narrative object contract for UI

### Phase 2 - Command View
**Target:** Week 2

- build the new landing experience,
- implement priority narrative cards,
- add recommendation state,
- add explanation summaries,
- simplify health/status into one mission-aware status block.

**Deliverables**

- working landing page
- urgency classification rules
- recommendation logic v1

### Phase 3 - Investigation View
**Target:** Weeks 3-4

- build narrative-centric deep-dive page,
- integrate timeline, actors, provenance, evidence, and campaign context,
- add explicit Why Scored High explanation,
- add freshness and completeness markers.

**Deliverables**

- unified narrative workspace
- evidence panel
- confidence and freshness indicators

### Phase 4 - Action View
**Target:** Week 5

- redesign approval workflow around narrative context,
- group assets by strategy and format,
- expose policy and audit state,
- show channel readiness and deployment blockers before action.

**Deliverables**

- governed action workspace
- asset review flow
- readiness validation surface

### Phase 5 - Outcome View
**Target:** Week 6

- connect deployments to outcomes,
- show pre/post NTI and effectiveness labels,
- integrate trajectory, ROI, and action history into one causal story,
- feed learning signals back into recommended next action.

**Deliverables**

- outcome dashboard
- effectiveness summary model
- feedback loop hooks

### Phase 6 - System Console Separation
**Target:** Parallel across Phases 2-6

- move health, worker, collector, and infra-heavy panels to admin/system area,
- preserve troubleshooting capability,
- reduce analyst cognitive noise.

**Deliverables**

- separate system console
- analyst-safe main experience

---

## 14. Success Criteria

The redesign is successful when:

- a user understands what to do in under 30 seconds,
- every priority narrative has a visible recommended next action,
- every narrative can be investigated from one coherent page,
- every response action is explainable and governed,
- every completed action can be measured from the same workflow,
- empty states explain themselves,
- and no critical signal is hidden behind tab sprawl or ambiguous charts.

### Quantitative success targets

- reduce time-to-first-meaningful-action for a new operator by at least 50%,
- reduce clicks required from threat identification to asset approval,
- increase approval throughput on valid assets,
- reduce operator confusion/support burden,
- and increase usage of outcome/effectiveness views after deployment.

---

## 15. Ownership Model

### Product

- own workflow definition,
- narrative state model,
- decision states,
- and success measurement.

### Design

- own information hierarchy,
- interaction clarity,
- empty-state and trust-state treatment,
- and system/analyst visual separation.

### Engineering

- own implementation,
- query resilience,
- view composition,
- state persistence,
- and instrumentation.

### Architecture

- own guardrails,
- workflow integrity,
- governance visibility,
- and adherence to NOS operating principles.

---

## 16. Final Assessment

Current state:

> Strong intelligence platform, weak operator experience.

Target state:

> **Unified narrative decision cockpit**

The backend already thinks like an intelligence system. The dashboard must now do the same.

This redesign should not be treated as cosmetic UI work. It is an architectural correction that brings the user interface into alignment with the true operating model of Narrative OS.

---

**Approved Direction:** Proceed with dashboard redesign as a product and architecture priority.  
**Chief Architect Determination:** Mandatory for enterprise readiness and operator effectiveness.
