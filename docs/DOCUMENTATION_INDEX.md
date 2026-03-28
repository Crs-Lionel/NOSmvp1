# Documentation Index

Project documentation is organized by purpose. Operational truth, product guidance, architecture decisions, and time-bound planning are kept in separate folders so each has a clear owner and review cadence.

## Start Here

- [README.md](../README.md) - repository overview, quick start, and local development entry point
- [CONTRIBUTING.md](../CONTRIBUTING.md) - documentation governance rules, folder taxonomy, and PR expectations
- [Documentation Standards](DOCUMENTATION_STANDARDS.md) - writing standards for README, product, operations, architecture, security, planning, and status documents

## Product

User-facing workflows, API usage, and analyst guidance.

- [API Quickstart](product/API_QUICKSTART.md) - core API flows, example requests, and common endpoints
- [Analyst Guide](product/ANALYST_GUIDE.md) - dashboard workflow, approvals, deployments, and analyst-facing concepts

## Operations

How to run, deploy, restore, and troubleshoot the system.

- [Runbook](operations/RUNBOOK.md) - routine verification, backup/restore, and pre-deploy checks
- [Deployment Guide](operations/DEPLOYMENT.md) - environment setup, deployment topology, and rollout expectations
- [Incident Response](operations/INCIDENT_RESPONSE.md) - incident severity, response flow, and recovery procedure

## Architecture

System design and long-lived technical direction.

- [Ontology Roadmap](architecture/ONTOLOGY_ROADMAP.md) - ontology model, design direction, and technical evolution
- [Control Plane and Federation](architecture/CONTROL_PLANE_AND_FEDERATION.md) - node identity, hub-and-spoke control plane, policy runtime, and federation governance layer
- [Architecture Diagrams](architecture/DIAGRAMS.md) - full 15-diagram Mermaid pack: system architecture, mission flow, ingestion, intelligence pipeline, generation, deployment, ERD, governance, topology, security, control plane, swimlane, state machine, observability, roadmap
- `architecture/adr-*` - architecture decision records for major engineering decisions such as tenant isolation, queue semantics, and storage boundaries

## Security and Compliance

Security posture, service commitments, and trust controls.

- [SOC 2 Readiness](security/SOC2_READINESS.md) - current control posture and implementation status
- [SLA](security/SLA.md) - service targets, recovery objectives, and measurement expectations

## Planning

Active engineering planning. Working documents, not permanent truth.

- [Roadmap](planning/ROADMAP.md) - product and engineering milestones
- [Execution Plan](planning/EXECUTION_PLAN.md) - current implementation sequencing and delivery plan

## Status

Time-bound leadership snapshots. Dated filenames, never silently overwritten.

- [Chief Architect Report (2026-03-23)](status/CHIEF_ARCHITECT_REPORT_2026-03-23.md) - enterprise architecture report covering ingestion, processing, anti-narrative creation, and deployment
- [Chief Architect Dashboard Redesign Program (2026-03-23)](status/CHIEF_ARCHITECT_DASHBOARD_REDESIGN_PROGRAM_2026-03-23.md) - narrative decision system redesign directive for the dashboard
- [Dashboard Redesign TODO (2026-03-23)](status/DASHBOARD_REDESIGN_TODO_2026-03-23.md) - reconciled execution tracker for dashboard redesign completion
- [Chief Architect Market Readiness Upgrade TODO (2026-03-23)](status/CHIEF_ARCHITECT_MARKET_READINESS_UPGRADE_TODO_2026-03-23.md) - upgrade program to reach enterprise-grade claim readiness without product drift
- [Public Claims Registry (2026-03-23)](status/PUBLIC_CLAIMS_REGISTRY_2026-03-23.md) - current evidence-backed claim governance registry
- [CTO Status Report (2026-03-22)](status/CTO_STATUS_REPORT_2026-03-22.md) - Phase 7 closure: control plane, policy runtime, and federation governance complete; CA acceptance and Palantir-class determination

## Archive

Documents that are no longer current but retained for historical reference. Examples: completed execution plans, superseded status reports, retired roadmap versions.

- [`archive/`](archive/) - browse retained historical documents here

---

## Documentation Rules

When adding a new document:

1. Keep `README.md` as the front door only - no content, only links.
2. Put user workflows in `product/`.
3. Put operational procedures in `operations/`.
4. Put durable system design in `architecture/`.
5. Put compliance and service commitments in `security/`.
6. Put active plans in `planning/`.
7. Put dated leadership updates in `status/` with a date suffix in the filename.
8. Archive stale documents instead of leaving them at the repository root or overwriting silently.
9. Prefer an ADR in `architecture/adr-*.md` over a long narrative report for any major engineering decision.

## Ownership

| Folder | Owner |
|---|---|
| `architecture/`, `operations/`, `planning/` | Engineering |
| `product/` | Product / Solutions |
| `security/`, `status/` | Security / Leadership |

## Review Cadence

| Folder | Cadence |
|---|---|
| `operations/`, `security/` | Quarterly or after major incidents |
| `architecture/` | When major design decisions change |
| `planning/` | Continuously during active execution |
| `status/` | Date-stamped; never overwritten silently |
