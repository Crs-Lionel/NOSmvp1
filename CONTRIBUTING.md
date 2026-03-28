# Contributing to Narrative OS

## Documentation Governance

Documentation is organized by purpose, audience, and lifespan under [`docs/`](docs/DOCUMENTATION_INDEX.md). Keep the structure clean so operational truth, architecture, planning, and status reporting do not get mixed together.

### Rules

- `README.md` and `CONTRIBUTING.md` are the only Markdown files allowed at the repository root.
- All other documentation must live under `docs/`.
- New documents must be placed in the folder that matches their purpose:

  | Folder | What belongs here |
  |---|---|
  | `docs/product/` | User guides, analyst workflows, API-facing usage |
  | `docs/operations/` | Runbooks, deployment, incident response, backup/restore |
  | `docs/architecture/` | Durable design documents and ADRs (`adr-NNN-*.md`) |
  | `docs/security/` | Security posture, compliance, SLA/SLO, retention policy |
  | `docs/planning/` | Active execution plans and roadmaps |
  | `docs/status/` | Dated leadership or project status snapshots |
  | `docs/archive/` | Superseded or historical documents |

- Time-bound documents must carry a date in the filename: `CTO_STATUS_REPORT_2026-03-21.md`, not `CTO_STATUS_REPORT.md`.
- Planning documents are working documents, not permanent truth. When superseded or completed, move them to `docs/archive/` rather than deleting or overwriting.
- Do not create a duplicate entry-point doc. If a new document is needed, link it from [`docs/DOCUMENTATION_INDEX.md`](docs/DOCUMENTATION_INDEX.md) instead of expanding `README.md`.

### Questions Every New Doc Must Answer

Before opening a PR that adds a document, make sure it clearly answers:

1. **Who is the audience?** (operators, analysts, engineers, leadership)
2. **What is the lifespan?** (durable reference, operational procedure, active plan, or point-in-time snapshot)
3. **Where does it live when it is no longer current?** (`docs/archive/` or deleted)

### Review Discipline

- Update [`docs/DOCUMENTATION_INDEX.md`](docs/DOCUMENTATION_INDEX.md) whenever adding, moving, or archiving a document.
- Prefer updating an existing canonical document over creating a near-duplicate.
- If a document no longer reflects reality, update it immediately or move it to `docs/archive/`. Do not leave stale docs in place.

### PR Rule of Thumb

A PR is not documentation-complete if it:

- introduces a new Markdown file at the repository root (other than `README.md` or `CONTRIBUTING.md`)
- duplicates guidance that already exists in a canonical doc
- leaves an outdated plan or status doc in place instead of archiving it
- adds a doc without updating the Documentation Index
