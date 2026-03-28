# Source Onboarding Template

**Purpose:** Standardize how new source connectors are proposed, reviewed, implemented, and accepted into Narrative OS.  
**Audience:** Collection engineering, product, trust/governance, operations.

---

## 1. Mission Fit

Before adding a source, confirm it strengthens the Narrative OS mission:

- Detect
- Investigate
- Respond
- Measure

The source must improve one or more of:

- narrative detection breadth
- propagation visibility
- actor or campaign context
- response targeting
- outcome measurement

If the source mainly adds generic feed volume without narrative value, do not prioritize it.

---

## 2. Source Intake Record

Copy this section for each proposed source.

### Source Identity

- `source_name`:
- `display_name`:
- `platform_category`:
- `owner_team`:
- `status_target`: `supported` | `experimental` | `planned`
- `mission_value`:

### Access and Compliance

- `access_type`: `public` | `api_key` | `mixed` | `controlled`
- `terms_of_service_reviewed`:
- `compliance_tier`: `public_web` | `licensed_api` | `platform_api` | `restricted_review`
- `credential_requirements`:
- `data_retention_constraints`:
- `human_review_required`:

### Collection Design

- `collection_method`: `collector` | `collector_chain`
- `refresh_interval_minutes`:
- `freshness_sla_minutes`:
- `historical_access`: `limited` | `moderate` | `broad` | `variable`
- `expected_volume_profile`:
- `fallback_strategy`:

### Narrative Value

- `primary_operator_value`:
- `expected_signal_types`:
- `key fields expected from source`:
- `known blind spots`:

---

## 3. Engineering Checklist

- [ ] collector file created in `app/collectors/`
- [ ] source added to `app/config/sources.yaml`
- [ ] source metadata added to `app/services/source_registry.py`
- [ ] output normalized through `normalize_event()`
- [ ] credential handling reads env vars at call time
- [ ] retries, timeouts, and failure logging implemented
- [ ] source-specific tests added
- [ ] run-history behavior verified
- [ ] reliability scoring path verified
- [ ] dashboard/API inventory displays source correctly

---

## 4. Acceptance Criteria

A source is not `supported` until:

- it can be enabled and collected in a clean environment
- normalized events land in canonical storage
- run history reflects success/failure correctly
- readiness and capability inventory show the source accurately
- compliance classification is complete
- operator value is documented

If these conditions are not met, classify it as `experimental` or `planned`.

---

## 5. Handoff Notes

Every source handoff should include:

- sample raw payloads
- normalized event examples
- required env vars
- known rate limits
- failure modes
- compliance notes
- owner team
