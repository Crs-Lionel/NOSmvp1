"""Migration 0025 — Location + Psychological Vector nodes.

Adds geospatial and psychographic dimensions to the ontology world model.

New tables:
  ont_locations     — Geographic location objects (country, region, lat/lon)
  ont_psych_vectors — Psychological emotion vectors (FEAR, ANGER, PRIDE, etc.)

New relationship types written by pipeline after this migration:
  EVOKES       (Narrative → PsychVector)   — narrative exploits an emotion
  OBSERVED_IN  (Narrative → Location)      — narrative geographically anchored

Design:
  - Idempotent: CREATE TABLE IF NOT EXISTS throughout
  - Additive-only: no existing tables touched
  - Ontology-first: world model extended before application code
"""

from __future__ import annotations


def apply(cursor) -> None:
    """Apply migration 0025 — idempotent, safe to re-run."""

    # ── Location objects ──────────────────────────────────────────────────────
    # Locations are geographic entities where narratives have been observed.
    # Derived from: post metadata (country_code), text mentions, actor platforms.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_locations (
            id              TEXT        PRIMARY KEY,
            name            TEXT        NOT NULL,
            country_code    TEXT,
            region          TEXT,
            lat             REAL,
            lon             REAL,
            narrative_count INTEGER     DEFAULT 0,
            created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Index for country-scoped queries
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_locations_country
        ON ont_locations (country_code)
    """)

    # ── Psychological Vector objects ──────────────────────────────────────────
    # PsychVectors represent emotional dimensions that narratives exploit.
    # Critical for counter-narrative targeting: fear-based narratives require
    # reassurance responses; anger-based require de-escalation.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_psych_vectors (
            id              TEXT        PRIMARY KEY,
            vector_type     TEXT        NOT NULL,
            -- FEAR / ANGER / PRIDE / DISGUST / HOPE / OUTRAGE / ANXIETY / GRIEF
            label           TEXT        NOT NULL,
            description     TEXT,
            narrative_count INTEGER     DEFAULT 0,
            created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Index for type-scoped queries
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_psych_vector_type
        ON ont_psych_vectors (vector_type)
    """)

    # ── Seed standard psychological vectors ──────────────────────────────────
    # These are the canonical emotion types the labeler can assign.
    # Using INSERT OR IGNORE / ON CONFLICT DO NOTHING so re-runs are safe.
    seed_vectors = [
        ("FEAR",    "Fear",    "Narratives designed to generate anxiety about safety or survival"),
        ("ANGER",   "Anger",   "Narratives designed to generate outrage or hostility"),
        ("PRIDE",   "Pride",   "Narratives designed to generate nationalist or group pride"),
        ("DISGUST", "Disgust", "Narratives designed to generate moral revulsion"),
        ("HOPE",    "Hope",    "Narratives that exploit aspirational or optimistic framing"),
        ("OUTRAGE", "Outrage", "Narratives designed to generate moral outrage at perceived injustice"),
        ("ANXIETY", "Anxiety", "Narratives that exploit uncertainty and existential worry"),
        ("GRIEF",   "Grief",   "Narratives that exploit collective mourning or loss"),
    ]

    for vec_type, label, desc in seed_vectors:
        import hashlib
        vec_id = hashlib.md5(vec_type.encode()).hexdigest()
        try:
            cursor.execute(
                """
                INSERT INTO ont_psych_vectors (id, vector_type, label, description)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (vec_id, vec_type, label, desc),
            )
        except Exception:
            # SQLite fallback
            try:
                cursor.execute(
                    "INSERT OR IGNORE INTO ont_psych_vectors (id, vector_type, label, description) VALUES (?,?,?,?)",
                    (vec_id, vec_type, label, desc),
                )
            except Exception:
                pass
