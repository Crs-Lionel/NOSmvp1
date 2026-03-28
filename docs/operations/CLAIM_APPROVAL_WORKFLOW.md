# Narrative OS Claim Approval Workflow

**Purpose:** Define how numeric, competitive, and enterprise-grade product claims are approved before public use.

---

## 1. Claim Classes

- `Operational claim`
  Example: Narrative OS supports governed deployment preflight.
- `Numeric claim`
  Example: X source connectors or Y% effectiveness rate.
- `Competitive claim`
  Example: faster or broader than another platform.
- `Enterprise / mission claim`
  Example: enterprise-ready governance or mission-critical deployment support.

---

## 2. Required Approvals

- `Operational claim`
  Required approvers: Product, owning engineering lead
- `Numeric claim`
  Required approvers: Chief Architecture, Product, GTM
- `Competitive claim`
  Required approvers: Chief Architecture, Product, Legal Review
- `Enterprise / mission claim`
  Required approvers: Chief Architecture, Product, Security / Governance

---

## 3. Minimum Evidence Required

- Direct code or runtime artifact backing the claim
- Named evidence owner
- Benchmark metric or review note showing why the claim is supportable
- Date of last review
- Explicit status:
  - `can_claim_now`
  - `can_claim_after_validation`
  - `do_not_claim`

---

## 4. Review Cadence

- Claims registry review: quarterly
- Numeric claims: revalidated before every external release or deck update
- Competitive claims: revalidated before every external publication
- Mission-critical claims: require architecture signoff on every major wording change

---

## 5. Rules

- Never publish a numeric claim without benchmark evidence.
- Never publish a competitive claim from aspiration or roadmap alone.
- Never describe trajectory attribution as sole causality.
- Never claim real-time or autonomous operation without measured proof.
