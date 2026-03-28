"""
Narrative Mutation Detector for Narrative OS.

Detects when a narrative changes its framing mid-spread — a common tactic
when the original narrative is suppressed or debunked.

Example: "Vaccines cause autism" → "Doctors hiding the truth about vaccines"

Algorithm:
  1. Load all events for a narrative cluster in the lookback window
  2. Split events into 24-hour time buckets
  3. Compute embedding centroid for each bucket
  4. If cosine distance between consecutive bucket centroids > threshold → flag as mutation
  5. Use LLM to describe the framing shift (original vs new framing)

The threshold is tuned to avoid false positives from normal narrative evolution.
A mutation is a SUDDEN DIRECTIONAL SHIFT, not gradual drift.

Storage:
  narrative_mutations table (migration 0022 — created by this module if missing)

Usage:
    from app.intelligence.narrative_mutation import detect_mutations, MutationEvent

    mutations = detect_mutations(narrative_id=42, lookback_hours=168)
    for m in mutations:
        print(f"Mutation at {m.detected_at}: {m.original_framing} → {m.new_framing}")
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause

logger = get_logger("narrative_mutation")

# ── Configuration ─────────────────────────────────────────────────────────────
MUTATION_THRESHOLD = 0.35   # Cosine distance (0=identical, 1=opposite). 0.35 = significant shift
MIN_EVENTS_PER_BUCKET = 3   # Minimum events needed to compute a reliable centroid
BUCKET_HOURS = 24           # Time bucket size in hours


@dataclass
class MutationEvent:
    narrative_id: int
    detected_at: str
    bucket_start: str
    bucket_end: str
    similarity_score: float         # Cosine distance to previous bucket (higher = more different)
    original_framing: str           # LLM-generated description of previous framing
    new_framing: str                # LLM-generated description of new framing
    event_count_before: int
    event_count_after: int
    analyst_verified: bool = False
    id: int | None = None


def detect_mutations(
    narrative_id: int,
    *,
    lookback_hours: int = 168,   # 7 days
    threshold: float = MUTATION_THRESHOLD,
) -> list[MutationEvent]:
    """Detect framing mutations in a narrative cluster.

    Args:
        narrative_id: ID of the narrative cluster to analyse.
        lookback_hours: How far back to look for events.
        threshold: Cosine distance threshold for flagging a mutation (0–1).

    Returns:
        List of MutationEvent objects, sorted oldest first.
    """
    events = _load_events(narrative_id, lookback_hours)
    if len(events) < MIN_EVENTS_PER_BUCKET * 2:
        logger.debug(
            "Narrative %d: only %d events in %dh window — skipping mutation detection",
            narrative_id, len(events), lookback_hours,
        )
        return []

    buckets = _bucket_events(events, BUCKET_HOURS)
    if len(buckets) < 2:
        return []

    centroids = _compute_centroids(buckets)
    if len(centroids) < 2:
        return []

    mutations = _find_mutations(narrative_id, buckets, centroids, threshold)

    if mutations:
        _persist_mutations(narrative_id, mutations)

    return mutations


def get_narrative_mutations(narrative_id: int) -> list[dict]:
    """Retrieve stored mutations for a narrative from the database."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import read_sql_query
        conn = get_connection()
        df = read_sql_query(
            """
            SELECT nm.id, nm.narrative_id, nm.detected_at, nm.bucket_start, nm.bucket_end,
                   similarity_score, original_framing, new_framing,
                   event_count_before, event_count_after, analyst_verified
            FROM narrative_mutations nm
            JOIN generated_narratives gn ON gn.id = nm.narrative_id
            WHERE nm.narrative_id = ? AND gn.tenant_id = ?
            ORDER BY detected_at ASC
            """,
            conn,
            params=(narrative_id, get_tenant_id()),
        )
        if df.empty:
            return []
        return df.to_dict(orient="records")
    except Exception as exc:
        logger.debug("Could not load mutations for narrative %d: %s", narrative_id, exc)
        return []


# ── Internal helpers ──────────────────────────────────────────────────────────

def _load_events(narrative_id: int, lookback_hours: int) -> list[dict]:
    """Load events for a narrative cluster from the database."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import read_sql_query
        conn = get_connection()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        df = read_sql_query(
            """
            SELECT e.event_id, e.title, e.content, e.created_at, e.embedding
            FROM narrative_events e
            JOIN narrative_event_links l ON l.event_id = e.event_id
            JOIN generated_narratives gn ON gn.id = l.narrative_id
            WHERE l.narrative_id = ?
              AND e.created_at >= ?
              AND gn.tenant_id = ?
            ORDER BY e.created_at ASC
            LIMIT 2000
            """,
            conn,
            params=(narrative_id, cutoff.isoformat(), get_tenant_id()),
        )
        if df.empty:
            return []
        return df.to_dict(orient="records")
    except Exception as exc:
        logger.debug("Could not load events for mutation detection: %s", exc)
        # Fallback: load from generated_narratives posts_json
        return _load_events_from_posts(narrative_id)


def _load_events_from_posts(narrative_id: int) -> list[dict]:
    """Fallback: extract posts from generated_narratives.posts_json."""
    import json as _json
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import read_sql_query
        conn = get_connection()
        t_clause, t_params = tenant_clause()
        df = read_sql_query(
            f"SELECT posts_json, created_at FROM generated_narratives WHERE id = ? AND {t_clause}",
            conn,
            params=(narrative_id, *t_params),
        )
        if df.empty:
            return []
        posts_raw = df.iloc[0].get("posts_json") or "[]"
        posts = _json.loads(str(posts_raw))
        base_time = df.iloc[0].get("created_at") or datetime.now(timezone.utc).isoformat()
        events = []
        for i, post in enumerate(posts[:500]):
            if isinstance(post, dict):
                text = post.get("content") or post.get("title") or str(post)
                ts = post.get("created_at") or base_time
            else:
                text = str(post)
                ts = base_time
            events.append({"event_id": i, "content": text, "created_at": ts, "embedding": None})
        return events
    except Exception as exc:
        logger.debug("Fallback event load failed: %s", exc)
        return []


def _bucket_events(events: list[dict], bucket_hours: int) -> list[list[dict]]:
    """Group events into time buckets."""
    if not events:
        return []

    from dateutil import parser as dateutil_parser

    def _parse_ts(ts: Any) -> datetime:
        try:
            if isinstance(ts, datetime):
                return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
            dt = dateutil_parser.parse(str(ts))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)

    events_with_ts = [(e, _parse_ts(e.get("created_at"))) for e in events]
    events_with_ts.sort(key=lambda x: x[1])

    if not events_with_ts:
        return []

    start_time = events_with_ts[0][1]
    bucket_delta = timedelta(hours=bucket_hours)

    buckets: list[list[dict]] = []
    current_bucket: list[dict] = []
    current_end = start_time + bucket_delta

    for event, ts in events_with_ts:
        while ts >= current_end:
            if len(current_bucket) >= MIN_EVENTS_PER_BUCKET:
                buckets.append(current_bucket)
            current_bucket = []
            current_end += bucket_delta
        current_bucket.append(event)

    if len(current_bucket) >= MIN_EVENTS_PER_BUCKET:
        buckets.append(current_bucket)

    return buckets


def _compute_centroids(buckets: list[list[dict]]) -> list[list[float] | None]:
    """Compute embedding centroid for each bucket."""
    centroids = []
    for bucket in buckets:
        centroid = _bucket_centroid(bucket)
        centroids.append(centroid)
    return centroids


def _bucket_centroid(events: list[dict]) -> list[float] | None:
    """Compute mean embedding for a list of events."""
    # Try to use stored embeddings first
    stored = []
    for e in events:
        emb = e.get("embedding")
        if emb is not None:
            try:
                if isinstance(emb, (bytes, bytearray)):
                    import numpy as np
                    vec = np.frombuffer(emb, dtype=np.float32).tolist()
                elif isinstance(emb, list):
                    vec = emb
                else:
                    continue
                stored.append(vec)
            except Exception:
                pass

    if len(stored) >= MIN_EVENTS_PER_BUCKET:
        try:
            import numpy as np
            return np.mean(stored, axis=0).tolist()
        except Exception:
            pass

    # Fallback: TF-IDF based centroid from text
    texts = [str(e.get("content") or e.get("title") or "") for e in events]
    texts = [t for t in texts if len(t) > 10]
    if not texts:
        return None

    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        import numpy as np
        vectorizer = TfidfVectorizer(max_features=200, stop_words="english")
        matrix = vectorizer.fit_transform(texts)
        centroid = np.asarray(matrix.mean(axis=0)).flatten().tolist()
        return centroid
    except Exception as exc:
        logger.debug("Centroid computation failed: %s", exc)
        return None


def _cosine_distance(a: list[float], b: list[float]) -> float:
    """Compute cosine distance between two vectors (1 - cosine_similarity)."""
    try:
        import numpy as np
        va, vb = np.array(a), np.array(b)
        norm_a, norm_b = np.linalg.norm(va), np.linalg.norm(vb)
        if norm_a == 0 or norm_b == 0:
            return 1.0
        return float(1 - np.dot(va, vb) / (norm_a * norm_b))
    except Exception:
        return 0.0


def _describe_framing_shift(old_texts: list[str], new_texts: list[str]) -> tuple[str, str]:
    """Use LLM to describe the framing shift between two sets of texts."""
    old_sample = " ".join(old_texts[:5])[:800]
    new_sample = " ".join(new_texts[:5])[:800]

    from app.services.llm_service import wrap_untrusted_content

    prompt = (
        f"Two groups of posts about the same topic show a change in framing.\n\n"
        f"EARLIER POSTS:\n{wrap_untrusted_content(old_sample)}\n\n"
        f"LATER POSTS:\n{wrap_untrusted_content(new_sample)}\n\n"
        f"Describe in one sentence (max 100 chars): what was the original framing?\n"
        f"Describe in one sentence (max 100 chars): what is the new framing?\n"
        f"Format:\nORIGINAL: <sentence>\nNEW: <sentence>"
    )

    try:
        from app.services.llm_service import chat_completion
        response = chat_completion(prompt)
        lines = response.strip().splitlines()
        original = next((l.replace("ORIGINAL:", "").strip() for l in lines if l.startswith("ORIGINAL:")), old_sample[:100])
        new = next((l.replace("NEW:", "").strip() for l in lines if l.startswith("NEW:")), new_sample[:100])
        return original[:200], new[:200]
    except Exception:
        return old_sample[:200], new_sample[:200]


def _find_mutations(
    narrative_id: int,
    buckets: list[list[dict]],
    centroids: list[list[float] | None],
    threshold: float,
) -> list[MutationEvent]:
    """Compare consecutive bucket centroids and detect mutations."""
    from dateutil import parser as dateutil_parser

    mutations = []

    for i in range(1, len(centroids)):
        prev_centroid = centroids[i - 1]
        curr_centroid = centroids[i]

        if prev_centroid is None or curr_centroid is None:
            continue

        distance = _cosine_distance(prev_centroid, curr_centroid)

        if distance >= threshold:
            logger.info(
                "Narrative %d: mutation detected between bucket %d and %d (distance=%.3f)",
                narrative_id, i - 1, i, distance,
            )

            prev_texts = [str(e.get("content") or "") for e in buckets[i - 1]]
            curr_texts = [str(e.get("content") or "") for e in buckets[i]]

            original_framing, new_framing = _describe_framing_shift(prev_texts, curr_texts)

            # Get bucket timestamps
            def _ts(events: list[dict], idx: int) -> str:
                ts_raw = events[idx].get("created_at") if events else None
                if ts_raw:
                    try:
                        return dateutil_parser.parse(str(ts_raw)).isoformat()
                    except Exception:
                        pass
                return datetime.now(timezone.utc).isoformat()

            mutations.append(MutationEvent(
                narrative_id=narrative_id,
                detected_at=datetime.now(timezone.utc).isoformat(),
                bucket_start=_ts(buckets[i - 1], 0),
                bucket_end=_ts(buckets[i], -1),
                similarity_score=round(distance, 4),
                original_framing=original_framing,
                new_framing=new_framing,
                event_count_before=len(buckets[i - 1]),
                event_count_after=len(buckets[i]),
            ))

    return mutations


def _persist_mutations(narrative_id: int, mutations: list[MutationEvent]) -> None:
    """Store detected mutations in the database (creates table if needed)."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()

        # Create table if it doesn't exist (migration fallback)
        execute(conn, """
            CREATE TABLE IF NOT EXISTS narrative_mutations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                narrative_id INTEGER NOT NULL,
                detected_at TEXT NOT NULL,
                bucket_start TEXT,
                bucket_end TEXT,
                similarity_score REAL,
                original_framing TEXT,
                new_framing TEXT,
                event_count_before INTEGER DEFAULT 0,
                event_count_after INTEGER DEFAULT 0,
                analyst_verified INTEGER DEFAULT 0,
                tenant_id TEXT NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001'
            )
        """, ())

        tenant_id = get_tenant_id()
        for m in mutations:
            execute(conn, """
                INSERT INTO narrative_mutations
                (narrative_id, detected_at, bucket_start, bucket_end,
                 similarity_score, original_framing, new_framing,
                 event_count_before, event_count_after, analyst_verified, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """, (
                m.narrative_id,
                m.detected_at,
                m.bucket_start,
                m.bucket_end,
                m.similarity_score,
                m.original_framing,
                m.new_framing,
                m.event_count_before,
                m.event_count_after,
                tenant_id,
            ))

        conn.commit()
        logger.info("Persisted %d mutation(s) for narrative %d", len(mutations), narrative_id)
    except Exception as exc:
        logger.warning("Failed to persist mutations for narrative %d: %s", narrative_id, exc)
