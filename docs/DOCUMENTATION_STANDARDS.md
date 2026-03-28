# Documentation Standards

This document defines the writing standard for Narrative OS documentation. The goal is not to make documents longer. The goal is to make each document trustworthy, audience-specific, easy to maintain, and aligned with how mature engineering organizations document real systems.

Use this together with [CONTRIBUTING.md](../CONTRIBUTING.md) and the [Documentation Index](DOCUMENTATION_INDEX.md).

## Core Principles

Every document in this repository should be:

- **Audience-specific**: written for a clear reader, not "everyone"
- **Source-of-truth aware**: explicit about what it owns and what it points to elsewhere
- **Operationally honest**: claims must match the implemented system, not aspiration
- **Time-aware**: plans and status snapshots must be visibly dated or versioned
- **Low-duplication**: canonical docs should be updated instead of cloned
- **Actionable**: readers should know what to do next after reading it

## Universal Structure

Every substantial document should answer these questions near the top:

1. What is this document for?
2. Who is it for?
3. When should someone use it instead of another document?

Recommended opening sections for most docs:

- `Purpose`
- `Audience`
- `Scope`
- `Related Documents`

## README Standard

`README.md` is the front door, not the full manual.

It should contain:

- one-paragraph repository overview
- current supported setup path
- standard commands
- high-level runtime/config expectations
- links into canonical docs

It should not contain:

- long architecture explanations
- incident procedures
- detailed compliance claims
- repeated copies of product or operations docs

## Product Docs Standard

Location: `docs/product/`

Examples:

- API guides
- analyst/operator workflows from the product perspective

Required qualities:

- oriented around user tasks
- uses concrete examples
- clearly distinguishes supported vs planned behavior
- includes prerequisites and expected outcomes

Recommended sections:

- `Purpose`
- `Audience`
- `Prerequisites`
- `Primary Workflows`
- `Examples`
- `Limits and Notes`
- `Related Documents`

## Operations Docs Standard

Location: `docs/operations/`

Examples:

- runbooks
- deployment guides
- incident response
- backup and restore procedures

Required qualities:

- step-oriented
- explicit prerequisites and rollback paths
- identifies what is safe in production vs local only
- identifies where evidence or verification should be captured

Recommended sections:

- `Purpose`
- `Audience`
- `When To Use This`
- `Prerequisites`
- `Procedure`
- `Verification`
- `Rollback or Recovery`
- `Escalation`
- `Related Documents`

Operational docs should prefer commands, checks, and decision points over narrative prose.

## Architecture Docs Standard

Location: `docs/architecture/`

Examples:

- system overviews
- ontology design
- ADRs

Required qualities:

- explains boundaries, responsibilities, and tradeoffs
- records why a decision exists
- distinguishes current state from target state
- avoids roadmap language unless the document is explicitly forward-looking

Recommended sections:

- `Purpose`
- `Scope`
- `System Context`
- `Key Components`
- `Data Flow`
- `Trust and Failure Boundaries`
- `Tradeoffs`
- `Open Questions`
- `Related Decisions`

For ADRs, use a short format:

- `Status`
- `Context`
- `Decision`
- `Consequences`

## Security and Compliance Docs Standard

Location: `docs/security/`

Examples:

- security posture
- SLA/SLO
- retention and compliance material

Required qualities:

- precise language
- explicit scope and assumptions
- no unsupported marketing claims
- clear distinction between implemented controls and planned controls

Recommended sections:

- `Purpose`
- `Scope`
- `Implemented Controls`
- `Known Gaps`
- `Operational Assumptions`
- `Evidence Sources`
- `Review Cadence`

Security and compliance docs must prefer "implemented", "documented", and "validated" over vague terms like "enterprise-grade" or "production-ready".

## Planning Docs Standard

Location: `docs/planning/`

Examples:

- roadmap
- execution plan

Required qualities:

- visibly non-canonical
- action-oriented
- owner-aware
- easy to archive when complete

Recommended sections:

- `Purpose`
- `Scope`
- `Current State`
- `Goals`
- `Workstreams`
- `Dependencies`
- `Risks`
- `Exit Criteria`

Planning docs should not be the only place where system truth lives.

## Status Docs Standard

Location: `docs/status/`

Examples:

- CTO one-pagers
- dated delivery or readiness reports

Required qualities:

- date in filename
- point-in-time framing
- explicit evidence vs inference
- clear statement of open risks

Recommended sections:

- `Date`
- `Audience`
- `Summary`
- `What Is Proven`
- `What Is Inferred`
- `Open Risks`
- `Next Actions`

Status docs must never silently replace previous snapshots. Create a new dated file instead.

## Professional Writing Rules

Use these across all docs:

- Prefer short declarative sentences.
- State what is true now before describing what is planned.
- Use absolute dates for status snapshots.
- Avoid undefined adjectives such as "robust", "enterprise", or "production-ready" unless backed by specifics.
- Use consistent names for components, tables, services, and queues.
- Link to the canonical document instead of restating it.
- If a document contains commands, include the expected verification step.

## Claim Discipline

Before making a strong claim, ask:

- Is this implemented in code?
- Is it exercised in CI or runtime verification?
- Is it documented somewhere canonical?
- Is it true in all supported environments or only some?

If the answer is partial, say so directly.

Good examples:

- "Postgres smoke verification runs in CI."
- "Multi-tenant isolation is enforced when `MULTI_TENANT=true` and tenant context is bound."
- "The deployment engine supports multiple channel adapters, but live credentialed publishing is not proven for every adapter."

## Canonical Ownership Rules

Each topic should have one canonical home:

- setup and navigation -> `README.md`
- document placement rules -> `CONTRIBUTING.md`
- documentation map -> `docs/DOCUMENTATION_INDEX.md`
- operational procedures -> `docs/operations/`
- architecture and decisions -> `docs/architecture/`
- security posture and commitments -> `docs/security/`

If a document duplicates one of these topics, reduce it to a link and keep the truth in the canonical location.

## Review Standard

When reviewing documentation changes, check:

- Is the document in the right folder?
- Is the audience clear?
- Does it contain unsupported claims?
- Does it duplicate an existing canonical document?
- Does it distinguish current state from planned state?
- Does it include the next action or verification path for the reader?
- Was `docs/DOCUMENTATION_INDEX.md` updated if needed?

## Templates To Follow Next

Recommended future additions:

- `docs/architecture/adr-template.md`
- `docs/operations/runbook-template.md`
- `docs/product/guide-template.md`
- `docs/status/status-template.md`

Until those templates exist, use the standards in this document as the baseline.
