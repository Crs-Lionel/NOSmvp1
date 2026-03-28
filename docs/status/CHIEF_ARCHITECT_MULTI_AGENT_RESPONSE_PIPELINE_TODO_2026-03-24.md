# Narrative OS Multi-Agent Response Pipeline TODO

**From:** Chief Architecture  
**Purpose:** Execution tracker for the staged anti-narrative response pipeline upgrade  
**Date:** 2026-03-24  
**Status Legend:** `TODO`, `IN_PROGRESS`, `DONE`

---

## Program Goal

Upgrade Narrative OS from single-pass response generation into a governed multi-stage response pipeline built on:

`Research Pack -> Specialist Generation -> Evaluation -> Rewrite -> Approval -> Deployment -> Learning`

---

## Workstreams

### Workstream A - Research Pack Foundation
- [x] Define the `Research Pack` concept and execution baseline
- [x] Build a reusable research-pack service on top of evidence, priority, provenance, and response history
- [x] Expose the research pack through the API
- [x] Surface research-pack context in the `Respond` workspace
- [x] Persist research-pack snapshots for response runs

### Workstream B - Response Orchestration
- [x] Add `ResponseRun` orchestration model
- [x] Define stage contracts for specialist generation
- [x] Add stage registry and retry policy
- [x] Add manager-gate verdicts and rewrite triggers

### Workstream C - Section and Component Evaluation
- [x] Add hook/body/CTA component model
- [x] Add section-level scoring and failure reasons
- [x] Add targeted rewrite actions by component

### Workstream D - Working Trace and Auditability
- [x] Persist stage outputs, critiques, and rewrites
- [x] Add build-trace export for approved assets
- [x] Link final assets to research pack, run history, and deployment history

### Workstream E - Learning Loop
- [x] Build narrative-specific response learning summaries
- [x] Feed prior effectiveness into future strategy selection
- [x] Expose learnings in API and dashboard

---

## Current Execution Slice

- [x] Start with research-pack foundation before orchestration
- [x] Next: add `ResponseRun` storage and stage lifecycle
- [x] Then: lock stage order, required outputs, and retry ceilings
- [x] Then: add evaluator/manager gates and rewrite loop
- [x] Then: add working trace and componentized asset assembly
- [x] Then: add learning summaries back into generation
