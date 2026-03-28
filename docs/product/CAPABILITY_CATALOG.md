# Narrative OS Capability Catalog

**Purpose:** Provide a single product-facing inventory of currently modeled source connectors, deployment channels, and runtime capability classes.  
**Source of truth:** `/api/v1/runtime/capabilities` and the source/channel registries in code.  
**Status:** Internal working catalog for packaging, GTM alignment, and claim readiness.

---

## 1. How To Read This Catalog

This catalog is intentionally aligned to the Narrative OS mission:

- Detect
- Investigate
- Respond
- Measure

It is not a generic widget inventory. It is a governed capability inventory intended to support:

- roadmap prioritization
- packaging and edition planning
- dashboard surfacing
- claim-readiness review
- connector and channel governance

---

## 2. Source Connector Classes

### Open/Public Web

- `Reddit`
- `RSS / Atom`
- `Hacker News`
- `Google News`
- `Wikipedia Events`
- `Finance News`
- `GDELT`
- `Search Trends`
- `Wikidata`
- `Telegram`
- `Mastodon`
- `Bluesky`
- `4chan`
- `Wayback / Internet Archive`
- `Common Crawl`

### Licensed / Credentialed APIs

- `News API`
- `Mediastack`
- `Twitter / X`
- `YouTube`
- `Instagram`
- `TikTok`
- `Pastebin`

### Controlled / Restricted Collection

- `Dark Web`
- `snscrape`

---

## 3. Source Inventory Fields

Each source is now modeled with:

- `display_name`
- `category`
- `access_type`
- `status`
- `collection_method`
- `compliance_tier`
- `maturity`
- `monitoring_profile`
- `historical_access`
- `default_refresh_interval_minutes`
- `freshness_sla_minutes`
- `owner`
- `required_env_vars`
- `configured_env_vars`
- `enabled`
- `configured`
- `readiness`
- `primary_operator_value`

This allows us to distinguish:

- `supported` vs `experimental`
- `supported` vs `experimental` vs `planned`
- `enabled` vs `disabled`
- `configured` vs `credential_blocked`
- `public_web` vs `licensed_api` vs `restricted_review`

---

## 4. Deployment Channel Classes

Current modeled deployment channels:

- `Logfile (Audit)`
- `Webhook`
- `Twitter`
- `Telegram`
- `WhatsApp`
- `Reddit`
- `Email`

Each channel is now modeled with:

- `channel_id`
- `channel_name`
- `ready`
- `maturity`
- `delivery_mode`
- `governance_tier`
- `primary_use_case`
- `rate_limit_rpm`
- `readiness`

---

## 5. Runtime Capability Summary

The runtime capability surface now exposes:

- environment and backend state
- model/provider configuration
- source catalog summary
- collector inventory
- deployment channel inventory
- source operational scorecards
- deployment validation state
- deployment preflight readiness

Summary fields include:

- `total_sources`
- `enabled_sources`
- `ready_sources`
- `credential_blocked_sources`
- `restricted_sources`
- `supported_sources`
- `experimental_sources`
- `planned_sources`
- `categories`
- `maturity`
- `compliance_tiers`
- `deployment_channels_total`
- `deployment_channels_ready`
- `collectors_enabled`
- `collectors_loadable`

---

## 6. Intended Uses

This catalog should be used for:

- dashboard source and channel scorecards
- product-edition planning
- connector onboarding discipline
- public claim review
- internal readiness reviews

This catalog should not be used for:

- public numeric claims without validation
- claiming all modeled connectors are production-ready
- implying real-time guarantees
- masking credential or compliance gaps

---

## 7. Claim Guidance

Safe claim direction supported by this catalog:

- multi-source narrative detection
- governed connector inventory
- deployment channel readiness tracking
- supported vs experimental capability separation
- auditable runtime capability visibility

Not yet safe from catalog alone:

- exact public provider counts as a value claim
- real-time guarantees
- universal deployment automation claims
- broad superiority claims versus all OSINT platforms

---

## 8. Next Upgrades

Recommended next upgrades on top of this catalog:

- connector owner field and operational owner routing
- live freshness telemetry versus target SLA per source
- channel credential validation details
- claim registry tied to evidence artifacts
- public-facing packaging matrix derived from this inventory
