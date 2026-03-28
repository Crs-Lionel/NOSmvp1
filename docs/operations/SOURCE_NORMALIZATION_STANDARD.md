# Source Normalization Standard

**Purpose:** Define the canonical event shape every collector must emit before data enters the Narrative OS pipeline.  
**Primary implementation:** [normalizer.py](/C:/Users/VINAYAK/narrative-os/narrative-os/app/services/normalizer.py)

---

## 1. Canonical Event Contract

All source collectors must normalize records through `normalize_event()` and emit:

- `event_id`
- `fingerprint`
- `platform`
- `source`
- `community`
- `author`
- `title`
- `content`
- `url`
- `created_at`
- `language`
- `metadata`

This is the minimum contract for all ingested events.

---

## 2. Required Field Guidance

- `platform`
  Use the operator-facing platform family, for example `reddit`, `telegram`, `youtube`, `news`.

- `source`
  Use the connector or feed identifier that best preserves provenance.

- `author`
  Preserve raw author identity when available. Do not fabricate names.

- `title`
  Use the source headline or post title when available.

- `content`
  Include the primary text body or best available textual representation.

- `url`
  Preserve a stable source URL whenever possible.

- `created_at`
  Store the source event timestamp in ISO 8601 format when available.

- `metadata`
  Preserve source-specific fields here instead of breaking the canonical contract.

---

## 3. Normalization Rules

- always call `normalize_event()` rather than building event dicts manually
- preserve provenance in `source`, `url`, and `metadata`
- do not drop useful source identifiers if they can fit in `metadata`
- do not overload canonical fields with channel-specific semantics
- use `metadata` for source-native extras such as post IDs, reactions, follower counts, thread IDs, media references, or raw tags
- prefer source timestamps over collector timestamps when source time is available

---

## 4. Fingerprint and Identity

`normalize_event()` computes:

- deterministic `fingerprint`
- stable `event_id`
- language fallback when language is missing

Collectors must not override this behavior unless there is a documented architectural exception.

---

## 5. Metadata Expectations

Recommended metadata fields where available:

- native source/post ID
- engagement counts
- media attachment references
- reply or thread linkage
- channel/community identifiers
- source reliability hints
- raw actor/account identifiers

Metadata should be JSON-serializable and safe for storage.

---

## 6. Anti-Patterns

Do not:

- emit custom event dicts that bypass `normalize_event()`
- store large raw payload blobs in canonical top-level fields
- use `content` for opaque JSON
- omit `source` or `platform`
- fabricate timestamps or URLs when none exist

---

## 7. Definition Of Done

A collector meets the normalization standard when:

- every event passes through `normalize_event()`
- canonical fields are populated consistently
- metadata carries source-specific extras without polluting the base schema
- sample normalized outputs are documented during source onboarding
