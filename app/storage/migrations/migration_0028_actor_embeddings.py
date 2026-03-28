"""Migration 0028 — Actor embedding cache + handle resolution tables.

Supports Phase 8 entity resolution upgrade: embedding-based fuzzy match
replacing bigram overlap for Tier 3 resolution.

New tables:
  ont_actor_embeddings — Cached sentence-transformer embeddings for actor names
  ont_actor_handles    — Cross-source platform handle → actor identity mapping

Design:
  - Embeddings are stored as JSON float arrays (portable, no pgvector dep)
  - Cache invalidates when canonical name changes (updated_at trigger)
  - Handle table enables @twitter_handle → canonical actor resolution
  - Both tables are additive; entity_resolver.py falls back to bigram if no
    embeddings cached (graceful degradation)
"""

from __future__ import annotations


def apply(cursor) -> None:
    """Apply migration 0028 — idempotent, safe to re-run."""

    # ── Actor embedding cache ─────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_actor_embeddings (
            actor_id        TEXT        PRIMARY KEY,
            -- Canonical name at time of embedding (invalidate if changed)
            canonical_name  TEXT        NOT NULL,
            -- Sentence-transformer embedding stored as JSON float array
            embedding       TEXT        NOT NULL,   -- JSON: [0.1, 0.3, ...]
            -- Model used to generate embedding
            model_name      TEXT        DEFAULT 'hash-fallback',
            -- Embedding dimension
            dim             INTEGER     DEFAULT 384,
            created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # ── Platform handle → actor identity mapping ─────────────────────────────
    # Enables: "@narendramodi" on Twitter → actor "Narendra Modi"
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_actor_handles (
            id              TEXT        PRIMARY KEY,
            actor_id        TEXT        NOT NULL,
            platform        TEXT        NOT NULL,
            handle          TEXT        NOT NULL,
            -- Confidence this handle belongs to the actor (0.0–1.0)
            confidence      REAL        DEFAULT 1.0,
            -- verified / inferred / disputed
            verification    TEXT        DEFAULT 'inferred',
            first_seen      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Unique constraint: one handle per platform per actor
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_ont_actor_handles_unique
        ON ont_actor_handles (platform, handle)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_actor_handles_actor
        ON ont_actor_handles (actor_id)
    """)
