# Narrative OS Public Claims Registry

**Owner:** Chief Architecture  
**Date:** 2026-03-23  
**Purpose:** Track which product claims are currently supportable, which require validation, and which should remain out of bounds.

---

## 1. Can Claim Now

- `Narrative OS is a narrative decision system built around Detect -> Investigate -> Respond -> Measure.`
  Evidence:
  - [CHIEF_ARCHITECT_DASHBOARD_REDESIGN_PROGRAM_2026-03-23.md](/C:/Users/VINAYAK/narrative-os/narrative-os/docs/status/CHIEF_ARCHITECT_DASHBOARD_REDESIGN_PROGRAM_2026-03-23.md)
  - [dashboard.py](/C:/Users/VINAYAK/narrative-os/narrative-os/dashboard.py)

- `Narrative OS supports multi-source narrative detection across public-web, licensed, and controlled connectors.`
  Evidence:
  - [CAPABILITY_CATALOG.md](/C:/Users/VINAYAK/narrative-os/narrative-os/docs/product/CAPABILITY_CATALOG.md)
  - [source_registry.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/services/source_registry.py)

- `Narrative OS separates supported and experimental collection surfaces and exposes connector readiness.`
  Evidence:
  - [source_registry.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/services/source_registry.py)
  - [runtime_capabilities.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/services/runtime_capabilities.py)

- `Narrative OS exposes source operational scorecards and deployment validation states for governed readiness review.`
  Evidence:
  - [runtime_capabilities.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/services/runtime_capabilities.py)
  - [run_history_repository.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/storage/run_history_repository.py)

- `Narrative OS supports AI-assisted response generation with approval and deployment workflow controls.`
  Evidence:
  - [respond.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/dashboard/views/respond.py)
  - [deployment_engine.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/deployment/deployment_engine.py)

- `Narrative OS exposes deployment channel readiness and governed action pathways.`
  Evidence:
  - [runtime_capabilities.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/services/runtime_capabilities.py)
  - [DEPLOYMENT_CHANNELS.md](/C:/Users/VINAYAK/narrative-os/narrative-os/docs/operations/DEPLOYMENT_CHANNELS.md)

---

## 2. Can Claim After Validation

- `Near-real-time monitoring`
  Missing proof:
  - measured freshness by source class
  - published SLAs
  - alert latency benchmarks

- `Scaled connector coverage`
  Missing proof:
  - connector owner mapping
  - operational health scorecard
  - validated provider count for public use

- `Reliable channel-integrated deployment automation`
  Missing proof:
  - delivery proof ingestion per channel
  - preflight and credential validation evidence
  - per-channel success-rate benchmarks

- `Enterprise-ready governance and audit`
  Missing proof:
  - formal claim-to-evidence mapping workflow
  - governance review checklist
  - broader tenant-safe export validation

- `Outcome-driven response optimization`
  Missing proof:
  - documented attribution methodology
  - stronger per-channel and per-format measurement evidence
  - internal evaluation results

---

## 3. Do Not Claim Yet

- exact provider counts as a public value claim
- exact module or widget counts as a product differentiator
- hard real-time guarantees
- autonomous narrative operations
- guaranteed causal impact of responses
- blanket superiority over all OSINT or influence platforms

---

## 4. Immediate Next Evidence Work

- publish runtime capability snapshot examples from `/api/v1/runtime/capabilities`
- add connector health and freshness scorecards
- add deployment credential validation and proof-of-delivery artifacts
- create packaged mission templates tied to current capability tiers
- formalize claim approval workflow between architecture, product, and GTM
