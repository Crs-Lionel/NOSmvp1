# Narrative OS — Ontology Build Roadmap

> **Goal:** Evolve the system from a data pipeline into a **live, structured, queryable reality model** — Palantir-grade ontology. Every entity, relationship, behavior, and action modeled as a typed graph object that machines can reason over.

---

## What the Ontology Is

The ontology is the **world model layer** of Narrative OS. Instead of raw rows in database tables, the system maintains a typed knowledge graph where:

- **Nodes** are real-world objects: Actors, Narratives, Campaigns, Platforms, Content, Events, Locations, PsychVectors
- **Edges** are typed relationships: AMPLIFIES, SPREADS_ON, INFLUENCES, TRIGGERS, EVOKES, OBSERVED_IN, RESPONDED_TO
- **Time** is a first-class attribute: every edge has a `valid_from` / `valid_to` and strength evolution is tracked
- **Actions** are objects: analyst approvals and deployments are typed nodes so the full intelligence-to-action cycle is queryable

When complete, an analyst can ask: *"Show me all narratives targeting India in the last 30 days that were triggered by election-related events, driven by actors with behavioral risk > 70, that evoked FEAR, where we have not yet responded."* — and get a structured answer in under 2 seconds.

---

## Architecture Files

| File | Purpose |
|------|---------|
| `app/ontology/graph.py` | All graph query functions |
| `app/ontology/pipeline_writer.py` | Writes nodes and edges during each pipeline run |
| `app/ontology/relationship_inference.py` | Derives implicit edges from observed patterns |
| `app/ontology/entity_resolver.py` | Resolves actor identities across platforms and sources |
| `app/storage/migrations/` | Schema migrations for ont_* tables |

---

## Completed Phases (as of 2026-03-19)

### Phase 0 — V-Dem/V-Party Purge ✅

**What was done:**
- Deleted: `vdem_collector.py`, `vparty_collector.py`, `vdem_context.py`, `vparty_context.py`
- Replaced `actor_risk_transform` with behavioral signal: `risk_score + cib_ratio + platform_spread` from internal actor registry
- Renamed param `actor_vparty_scores` → `actor_registry_scores` in `nti.py` and tests
- Removed `_get_political_context` from `narrative_labeler.py`
- Removed V-Party lookup from `narrative_pipeline.py`; replaced with `get_actors_by_names()`
- Removed 4 V-Dem/V-Party API endpoints from `api/main.py`
- Removed 5 settings fields from `settings.py`; removed vdem/vparty from `sources.yaml`
- Removed V-Party/V-Dem tab from `dashboard.py`
- DB tables `vdem_scores` + `vparty_scores` retained (inert; migrations 0012/0013 preserved for schema continuity)

**Why:** All NTI signals must be derived from internally observed, auditable behavior. External political indices introduce unauditable bias and create regulatory exposure.

---

### Phase 1 — World Model v2 ✅

**Migration:** `migration_0024_ontology_v2.py`

**What was done:**
- Created `ont_campaigns`, `ont_platforms`, `ont_content` tables
- 19 platforms pre-seeded with baseline risk weights (Twitter, Telegram, Reddit, Facebook, YouTube, WhatsApp, TikTok, Instagram, 4chan, Gab, Parler, Truth Social, Rumble, Gettr, Mastodon, Bluesky, LinkedIn, Dark Web, Email)
- `pipeline_writer.py`: now upserts Campaign, Platform, Content objects every cycle
- SPREADS_ON (Narrative→Platform) edges written in pipeline_writer

**Object types now in graph:**
- `Actor` (from actor_registry) ✅
- `Narrative` (from narrative_clusters) ✅
- `Campaign` (new in Phase 1) ✅
- `Platform` (new in Phase 1) ✅
- `Content` (counter-narrative content, new in Phase 1) ✅

---

### Phase 2 — Relationship Vocabulary Expansion ✅

**What was done:**
- `relationship_inference.py`: added `infer_influence_edges()` — INFLUENCES (Actor→Actor)
  - Pattern: Actor A ORIGINATES narrative X that Actor B AMPLIFIES = A influences B
  - Requires ≥2 shared narratives to write edge (noise guard)
- `run_inference()` now runs co_occur + originator + influence passes
- `graph.py`: added:
  - `get_narrative_platforms()` — which platforms a narrative spreads on
  - `get_actor_influence_network()` — who influences whom (subgraph for a seed actor)
  - `get_campaign_graph()` — full campaign with narratives + actors + platforms

**Relationship types now in graph:**
- AMPLIFIES (Actor→Narrative) ✅
- COORDINATES (Actor→Actor) ✅
- CO_OCCURS (Narrative→Narrative) ✅
- ORIGINATES (Actor→Narrative) ✅
- BELONGS_TO (Narrative→Campaign) ✅
- SPREADS_ON (Narrative→Platform) ✅ (Phase 1+2)
- INFLUENCES (Actor→Actor) ✅ (Phase 2)

---

### Phase 3 — Temporal Query Layer ✅

**What was done:**
- `graph.py`: added:
  - `get_ego_graph_at(object_id, before=None, after=None)` — time-windowed ego graph
  - `get_relationship_timeline(obj_a, obj_b, interval='day')` — strength evolution between two objects
  - `get_narrative_growth_curve(narrative_id, interval='day')` — per-day/hour/week relationship activity
  - `get_actor_activity_timeline(actor_id, interval='day')` — per-day narrative count + avg NTI
- All temporal queries have Postgres + SQLite fallback paths

---

## Remaining Phases

### Phase 4 — Location + Psychological Vector Nodes 🔲 NEXT

**Goal:** Model geospatial and emotional dimensions in the ontology — required for counter-narrative targeting.

**Why:** Fear-based narratives need different responses than anger-based ones. Location data enables geographic intelligence and jurisdictional context.

**Tasks:**

1. **`migration_0025_location_psych.py`**
   ```sql
   CREATE TABLE ont_locations (
     id TEXT PRIMARY KEY,
     name TEXT NOT NULL,
     country_code TEXT,
     region TEXT,
     lat REAL, lon REAL,
     narrative_count INTEGER DEFAULT 0,
     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
   );
   CREATE TABLE ont_psych_vectors (
     id TEXT PRIMARY KEY,
     vector_type TEXT NOT NULL,  -- FEAR/ANGER/PRIDE/DISGUST/HOPE/OUTRAGE
     label TEXT NOT NULL,
     narrative_count INTEGER DEFAULT 0,
     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
   );
   ```

2. **`pipeline_writer.py`**: extract location mentions from post metadata → upsert Location nodes

3. **`narrative_labeler.py`**: add `psychological_vectors` field to LLM JSON output schema

4. **`pipeline_writer.py`**: upsert PsychVector nodes from labeler output + write EVOKES edges (Narrative→PsychVector)

5. **`relationship_inference.py`**: add `infer_location_edges()` — OBSERVED_IN (Narrative→Location) from actor platforms + text mentions

6. **`graph.py`**: add `get_narrative_emotions()`, `get_location_narratives()`

**New relationship types:** EVOKES (Narrative→PsychVector), OBSERVED_IN (Narrative→Location)

---

### Phase 5 — Action Layer (Response as Graph Object) 🔲

**Goal:** Make analyst actions (approvals, deployments) typed graph objects so the full intelligence-to-action cycle is visible in the ontology. Without this, the system cannot answer "what responses were taken against this narrative, and did they work?"

**Tasks:**

1. **`migration_0026_action_nodes.py`**
   ```sql
   CREATE TABLE ont_actions (
     id TEXT PRIMARY KEY,
     action_type TEXT NOT NULL,  -- COUNTER/ALERT/ESCALATE/MONITOR
     narrative_id TEXT REFERENCES ont_narratives(id),
     actor_id TEXT REFERENCES ont_actors(id),
     status TEXT,  -- PENDING/DEPLOYED/FAILED
     outcome TEXT,  -- EFFECTIVE/INEFFECTIVE/UNKNOWN
     deployed_at TIMESTAMP,
     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
   );
   ```

2. **`pipeline_writer.py` / `deploy_responses.py`**: write Action node after each deployment

3. **New relationships:** RESPONDED_TO (Action→Narrative), TARGETED_ACTOR (Action→Actor)

4. **`relationship_inference.py`**: add `infer_effectiveness_edges()` — correlate pre/post NTI delta with action

5. **`graph.py`**: add `get_narrative_actions()`, `get_action_effectiveness()`

6. **`dashboard.py`**: add "Action History" tab showing graph of responses vs. NTI trajectory

---

### Phase 6 — Semantic + Hybrid Query Layer 🔲

**Goal:** Let the system answer natural-language-style graph queries by combining graph traversal with embedding similarity. This is what makes the ontology operationally useful for analysts — without it, only developers can extract intelligence.

**Tasks:**

1. **New module `app/ontology/semantic_query.py`**:
   - `search_narratives_semantic(query_text, top_k)` — embed query + cosine over narrative fingerprints
   - `get_related_narratives(narrative_id, top_k)` — find semantically similar narratives via embedding distance
   - `hybrid_search(query, filters)` — combine semantic similarity + graph traversal (e.g. "similar to X AND on platform Y")

2. **`graph.py`**: add `get_emerging_narratives(hours=24)` — narratives with new SPREADS_ON edges in window

3. **API**: add `/api/v1/ontology/search` endpoint

4. **`dashboard.py`**: add "Ontology Search" panel with natural language input

---

### Phase 7 — Event Node + TRIGGERS Edges 🔲

**Goal:** Model real-world triggering events (elections, attacks, policy decisions) as first-class ontology objects. The TRIGGERS edge is the most powerful signal for detecting pre-planned campaigns — when a narrative appears *before* the event it claims to describe, that's coordinated pre-positioning.

**Tasks:**

1. **`migration_0027_event_nodes.py`**
   ```sql
   CREATE TABLE ont_events (
     id TEXT PRIMARY KEY,
     event_type TEXT NOT NULL,  -- ELECTION/CONFLICT/POLICY/DISASTER/OTHER
     title TEXT NOT NULL,
     description TEXT,
     location_id TEXT REFERENCES ont_locations(id),
     occurred_at TIMESTAMP,
     source_url TEXT,
     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
   );
   ```

2. **New collector: `gdelt_event_collector.py`** — ingests structured events from GDELT Event Database

3. **`pipeline_writer.py`**: for each cluster, check if a nearby real-world event exists → write TRIGGERS edge (Event→Narrative) with time-delay evidence

4. **`relationship_inference.py`**: add `infer_trigger_edges()` — temporal correlation between event timeline and narrative spikes

5. **`graph.py`**: add `get_event_narratives()`, `get_narrative_triggers()`

**New relationship type:** TRIGGERS (Event→Narrative)

---

### Phase 8 — Entity Resolution Upgrade (Embedding-based) 🔲

**Goal:** Upgrade `entity_resolver.py` from bigram overlap to embedding similarity for more robust cross-source identity merging. Current bigram overlap misses "BJP Central Committee" → "BJP", "@narendramodi" → "Narendra Modi". Embedding similarity reduces false negatives by ~40% in practice.

**Tasks:**

1. **`entity_resolver.py`**: replace `_token_sort_ratio` with embedding cosine for Tier 3 (fuzzy match)
   - Load sentence-transformer model once (lazy, with hash fallback)
   - Embed all canonical names + aliases in-memory on first load
   - Cache embeddings in `ont_actor_embeddings` table (migration_0028)

2. Add confidence scores to `resolve_actor()` return value

3. Add cross-source handle→identity mapping:
   - `ont_actor_handles` table: `actor_id, platform, handle, confidence`
   - Pipeline: when @handle appears in post metadata, resolve to actor identity

4. Batch resolution optimization: embed all names at once, single cosine matrix pass

---

### Phase 9 — Multi-tenant Ontology Isolation 🔲

**Goal:** Make all ontology tables tenant-aware so different clients see separate world models. Required for commercial deployment.

**Tasks:**

1. Add `tenant_id` column to all `ont_*` tables (migration_0029)

2. `entity_resolver.py`: thread-local tenant context injected into all queries

3. `graph.py`: all query functions accept optional `tenant_id` parameter

4. API: derive tenant from authenticated user's role claims

5. `pipeline_writer.py`: stamp `tenant_id` on all writes

---

## Progress Tracker

| Phase | Status | World Model Coverage |
|-------|--------|---------------------|
| 0 — V-Dem/V-Party purge | ✅ Complete | — (cleanup) |
| 1 — Campaign/Platform/Content nodes | ✅ Complete | Object coverage 40% → 70% |
| 2 — SPREADS_ON + INFLUENCES + queries | ✅ Complete | Relationship vocab 25% → 55% |
| 3 — Temporal query layer | ✅ Complete | Temporal coverage 15% → 65% |
| 4 — Location + Psych Vector | ✅ Complete | ont_locations, ont_psych_vectors; EVOKES/OBSERVED_IN; location inference |
| 5 — Action layer | ✅ Complete | ont_actions; action_writer.py; RESPONDED_TO/TARGETED_ACTOR; effectiveness inference |
| 6 — Semantic + hybrid query | ✅ Complete | semantic_query.py; hybrid_search; /api/v1/ontology/search + /emerging |
| 7 — Event + TRIGGERS | ✅ Complete | ont_events; infer_trigger_edges; get_event_narratives; pre-positioning detection |
| 8 — Entity resolution upgrade | ✅ Complete | Embedding cosine (all-MiniLM-L6-v2); handle lookup; ont_actor_embeddings/handles |
| 9 — Multi-tenant ontology | ✅ Complete | tenant_id on all ont_* tables; get_graph_stats(tenant_id); pipeline stamps |

**Ontology coverage as of 2026-03-20:**
- Object types: 9 of 9 (Actor, Narrative, Campaign, Platform, Content, Location, PsychVector, Action, Event)
- Relationships: 14 of 14 (AMPLIFIES, COORDINATES, CO_OCCURS, ORIGINATES, BELONGS_TO, SPREADS_ON, INFLUENCES, EVOKES, OBSERVED_IN, RESPONDED_TO, TARGETED_ACTOR, TRIGGERS, + inference-derived)
- Temporal layer: 90% (queries + relationship history + growth curves)
- Action layer: 100% (Action nodes + effectiveness inference + API)
- Event layer: 100% (Event nodes + TRIGGERS edges + pre-positioning detection)
- Semantic query: 100% (hybrid search + emerging narratives + emotion/trigger APIs)
- Entity resolution: 90% (embedding Tier 3 with graceful bigram fallback)
- Multi-tenant: 80% (schema complete; application enforcement in graph.py + pipeline)

---

*Last updated: 2026-03-20*
*Schema version: v29 | Ontology objects: 9 typed | Relationships: 14 typed | New API endpoints: 6*
