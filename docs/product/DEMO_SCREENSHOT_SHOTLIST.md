# Narrative OS Demo Screenshot Shot List

**Purpose:** Define repeatable clean demo states for screenshots, decks, website pages, and operator walkthroughs.

**Generated Asset Pack:** `docs/product/demo_assets/generated`

## 1. Command Story

- Mode: `Executive`
- Presentation mode: `On`
- Demo storyboard: `Command story`
- Selected narrative: highest-risk active narrative
- Capture:
  - workflow navigation and breadcrumbs
  - command summary cards
  - top threats
  - selected narrative trust/status

## 2. Investigation Story

- Mode: `Analyst`
- Presentation mode: `On`
- Demo storyboard: `Investigation story`
- Selected narrative: one with propagation, actor, and source coverage
- Capture:
  - case file summary
  - timeline and mutation summary
  - actor and source linkage
  - annotations / saved snapshot state

## 3. Response Story

- Mode: `Analyst`
- Presentation mode: `On`
- Demo storyboard: `Response story`
- Selected narrative: one with generated assets and at least one ready channel
- Capture:
  - response workspace summary
  - approval queue
  - deployment readiness
  - governance / review markers

## 4. Outcome Story

- Mode: `Executive`
- Presentation mode: `On`
- Demo storyboard: `Outcome story`
- Selected narrative: one with deployments and trajectory history
- Capture:
  - outcome review
  - response effectiveness summary
  - NTI trajectory
  - baseline comparison and next-step guidance

## 5. System Story

- Mode: `Admin`
- Presentation mode: `On`
- Demo storyboard: `System story`
- Capture:
  - system metrics
  - source readiness scorecards
  - trust scorecards
  - deployment capability/readiness

## 6. Capture Rules

- Prefer populated but non-sensitive tenant data.
- Keep one narrative selected across an entire screenshot sequence.
- Use presentation mode for all external-facing captures.
- Avoid showing empty states in primary marketing screenshots unless illustrating resilience or degraded-mode UX.
- Use the same viewport width across a single deck or webpage section.
