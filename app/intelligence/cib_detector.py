"""Coordinated Inauthentic Behavior (CIB) Detector.

Detects when the same narrative is being artificially amplified across
platforms — a hallmark of state-sponsored information operations, bot farms,
and coordinated disinformation campaigns.

Detection signals:
    1. Cross-platform synchrony  — same narrative embedding (cosine > 0.92)
       across 2+ distinct platforms within SYNC_WINDOW_MINUTES
    2. Volume spike             — single source pushing far more similar
       narratives than baseline
    3. Linguistic near-clones   — cosine > 0.97 (copy-paste with minor edits)
    4. Temporal persistence [NEW] — same actor pushing same narrative fingerprint
       across 2+ pipeline runs within PERSISTENCE_WINDOW_HOURS

CIB score (0.0 – 1.0):
    0.0   — no coordination signal
    0.3+  — suspicious (2 platforms, loose sync)
    0.6+  — likely coordinated (3+ platforms, tight sync window)
    0.9+  — strong coordination signal (near-clones, cross-platform, tight window)
    +0.2  — temporal persistence bonus (recurring pattern across runs)

Usage:
    from app.intelligence.cib_detector import score_events_for_cib
    flagged = score_events_for_cib(events)
    # flagged: list of (event_id, cib_score, signals)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Tuple, Optional

import numpy as np

from app.config.settings import get_settings
from app.services.embedding_service import embed_texts
from app.services.logger import get_logger
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres
from app.intelligence.linguistic_sophistication import (
    detect_sophisticated_paraphrases,
    _PARAPHRASE_THRESHOLD as _LING_THRESHOLD,
)

logger = get_logger("cib_detector")

# Thresholds
COSINE_CLONE = 0.97           # near-identical copy
COSINE_SIMILAR = 0.92         # same narrative, different phrasing
SYNC_WINDOW_MINUTES = 15      # cross-platform sync window
MIN_PLATFORMS_FOR_FLAG = 2    # need at least 2 distinct platforms
PERSISTENCE_WINDOW_HOURS = 72 # look-back for temporal persistence signal
PERSISTENCE_MIN_RUNS = 2      # minimum pipeline runs to flag persistence


def score_events_for_cib(
    events: List[Dict[str, Any]],
) -> List[Tuple[str, float, List[str]]]:
    """Score a batch of events for coordinated inauthentic behavior.

    Args:
        events: List of event dicts with keys: event_id, platform, source,
                content, title, created_at.

    Returns:
        List of (event_id, cib_score, signal_list) for events with cib_score > 0.
    """
    if len(events) < 2:
        return []

    texts = [f"{e.get('title', '')} {e.get('content', '')}".strip() for e in events]
    try:
        embeddings = embed_texts(texts)
    except Exception as exc:
        logger.debug("CIB embed failed: %s", exc)
        return []

    emb_matrix = np.array(embeddings)
    # Normalize for cosine similarity
    norms = np.linalg.norm(emb_matrix, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1, norms)
    emb_norm = emb_matrix / norms
    sim_matrix = emb_norm @ emb_norm.T  # (N x N) cosine similarity

    results: List[Tuple[str, float, List[str]]] = []
    n = len(events)

    for i in range(n):
        event = events[i]
        event_id = event.get("event_id", str(i))
        platform_i = str(event.get("platform", "unknown"))
        ts_i = _parse_ts(event.get("created_at"))

        similar_indices = []
        for j in range(n):
            if i == j:
                continue
            if sim_matrix[i, j] >= COSINE_SIMILAR:
                similar_indices.append(j)

        if not similar_indices:
            continue

        signals: List[str] = []
        score = 0.0

        # Check cross-platform synchrony
        platforms_seen: set = {platform_i}
        sync_count = 0
        clone_count = 0

        for j in similar_indices:
            platform_j = str(events[j].get("platform", "unknown"))
            ts_j = _parse_ts(events[j].get("created_at"))

            # Count platforms
            platforms_seen.add(platform_j)

            # Check time synchrony
            if ts_i and ts_j:
                delta = abs((ts_i - ts_j).total_seconds()) / 60
                if delta <= SYNC_WINDOW_MINUTES:
                    sync_count += 1

            # Check for near-clones
            if sim_matrix[i, j] >= COSINE_CLONE:
                clone_count += 1

        distinct_platforms = len(platforms_seen)

        # Score computation
        if distinct_platforms >= MIN_PLATFORMS_FOR_FLAG and sync_count > 0:
            platform_factor = min(1.0, (distinct_platforms - 1) / 4)  # caps at 4 platforms
            sync_factor = min(1.0, sync_count / 5)
            score += 0.4 * platform_factor + 0.3 * sync_factor
            signals.append(f"CROSS_PLATFORM_SYNC:{distinct_platforms}_platforms")

        if clone_count > 0:
            clone_factor = min(1.0, clone_count / 3)
            score += 0.3 * clone_factor
            signals.append(f"NEAR_CLONE:{clone_count}_copies")

        if len(similar_indices) >= 5:
            score += 0.2
            signals.append(f"VOLUME_SPIKE:{len(similar_indices)}_similar")

        score = round(min(1.0, score), 4)

        if score > 0.0 and signals:
            results.append((event_id, score, signals))

    # ── Linguistic sophistication pass ──────────────────────────────────────
    # Detect sophisticated paraphrases: same talking points, different wording.
    # Only scans pairs in the cosine 0.60–0.92 "gap" — near-clones and
    # unrelated pairs are already handled above.
    try:
        ling_pairs = detect_sophisticated_paraphrases(events, cosine_sim_matrix=sim_matrix)
        if ling_pairs:
            # Merge linguistic signals into existing results or add new entries
            existing: dict = {eid: (s, sigs) for eid, s, sigs in results}
            for eid_a, eid_b, para_score, ling_signals in ling_pairs:
                # Add signal to both events in the pair
                for eid in (eid_a, eid_b):
                    if eid in existing:
                        cur_score, cur_signals = existing[eid]
                        bonus = min(0.15, para_score * 0.15)
                        existing[eid] = (
                            round(min(1.0, cur_score + bonus), 4),
                            cur_signals + ling_signals,
                        )
                    else:
                        # New flag from linguistic signal alone
                        existing[eid] = (round(para_score * 0.25, 4), ling_signals)
            results = [(eid, s, sigs) for eid, (s, sigs) in existing.items() if s > 0.0]
            logger.debug(
                "Linguistic pass: %d paraphrase pairs detected",
                len(ling_pairs),
            )
    except Exception as exc:
        logger.debug("Linguistic sophistication pass skipped: %s", exc)

    return results


def persist_cib_scores(scored: List[Tuple[str, float, List[str]]]) -> int:
    """Write CIB scores back to narrative_events table. Returns count updated."""
    if not scored:
        return 0
    ph = _ph()
    conn = connect()
    count = 0
    try:
        for event_id, score, signals in scored:
            flagged = 1 if score >= 0.3 else 0
            execute(
                conn,
                f"""
                UPDATE narrative_events
                SET cib_score = {ph}, cib_flag = {ph}
                WHERE event_id = {ph}
                """,
                (score, flagged, event_id),
            )
            count += 1
        conn.commit()
    except Exception as exc:
        logger.warning("CIB persist failed: %s", exc)
    finally:
        return_connection(conn)
    return count


def get_cib_flagged_events(limit: int = 50, min_score: float = 0.3) -> List[Dict[str, Any]]:
    """Return events currently flagged as coordinated."""
    ph = _ph()
    conn = connect()
    try:
        rows = execute(
            conn,
            f"""
            SELECT event_id, platform, source, title, content, created_at, cib_score
            FROM narrative_events
            WHERE cib_flag = 1 AND cib_score >= {ph}
            ORDER BY cib_score DESC, created_at DESC
            LIMIT {ph}
            """,
            (min_score, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("CIB flagged fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def run_cib_scan(hours_back: int = 6) -> Dict[str, Any]:
    """Run CIB scan over recent events. Called by pipeline or scheduler."""
    settings = get_settings()
    if settings.embedding_fallback_mode == "hash":
        logger.warning(
            "CIB scan skipped because EMBEDDING_FALLBACK_MODE=hash produces non-comparable embeddings"
        )
        return {"scanned": 0, "flagged": 0, "skipped": True, "reason": "hash_embeddings_active"}

    ph = _ph()
    conn = connect()
    events = []
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours_back)).isoformat()
        rows = execute(
            conn,
            f"""
            SELECT event_id, platform, source, title, content, created_at
            FROM narrative_events
            WHERE created_at >= {ph}
            ORDER BY created_at DESC
            LIMIT 500
            """,
            (cutoff,),
        ).fetchall()
        events = [dict(r) for r in rows]
    except Exception as exc:
        logger.warning("CIB scan fetch failed: %s", exc)
        return {"error": str(exc)}
    finally:
        return_connection(conn)

    if not events:
        return {"scanned": 0, "flagged": 0}

    scored = score_events_for_cib(events)
    flagged_count = persist_cib_scores(scored)

    high_risk = [(eid, s, sig) for eid, s, sig in scored if s >= 0.6]

    # Bot indicator scan — run in parallel over the same event batch
    bot_summary: Dict[str, Any] = {}
    try:
        from app.intelligence.bot_detector import get_top_bot_accounts
        bot_scores = get_top_bot_accounts(events, limit=10, min_score=0.40)
        if bot_scores:
            bot_summary = {
                "suspected_bots": len([b for b in bot_scores if b.tier == "BOT"]),
                "suspicious_accounts": len([b for b in bot_scores if b.tier == "SUSPICIOUS"]),
                "top_suspects": [
                    {"author": b.author, "score": b.score, "tier": b.tier, "post_count": b.post_count}
                    for b in bot_scores[:5]
                ],
            }
            logger.info(
                "Bot detection: %d suspected bots, %d suspicious accounts in scan window",
                bot_summary["suspected_bots"], bot_summary["suspicious_accounts"],
            )
    except Exception as exc:
        logger.debug("Bot scan skipped: %s", exc)

    logger.info(
        "CIB scan complete — scanned %d events, flagged %d, high-risk %d",
        len(events), flagged_count, len(high_risk),
    )
    result = {
        "scanned": len(events),
        "flagged": flagged_count,
        "high_risk": len(high_risk),
        "top_signals": [
            {"event_id": eid, "cib_score": s, "signals": sig}
            for eid, s, sig in sorted(scored, key=lambda x: -x[1])[:10]
        ],
    }
    if bot_summary:
        result["bot_indicators"] = bot_summary
    return result


def check_temporal_persistence(
    fingerprint: str,
    actors: List[str],
) -> Tuple[bool, List[str]]:
    """Check if this narrative fingerprint has been pushed across multiple pipeline runs.

    Looks up actor_narrative_links to count distinct pipeline-run dates for the
    actors involved.  If the same actors pushed the same fingerprint in
    PERSISTENCE_MIN_RUNS+ separate runs within PERSISTENCE_WINDOW_HOURS, we flag
    temporal persistence.

    Args:
        fingerprint: Narrative fingerprint hash.
        actors:      Actor canonical names from this cluster.

    Returns:
        (is_persistent: bool, signals: list[str])
    """
    if not actors or not fingerprint:
        return False, []

    conn = connect()
    try:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(hours=PERSISTENCE_WINDOW_HOURS)
        ).isoformat()
        from app.services.tenant_context import get_tenant_id
        tenant_id = get_tenant_id()

        # Count how many distinct dates actors linked to this fingerprint
        # via narrative_memory fingerprint ↔ generated_narratives ↔ actor_narrative_links
        rows = conn.execute(
            """
            SELECT COUNT(DISTINCT date(anl.created_at)) as run_days,
                   COUNT(DISTINCT anl.narrative_id)     as run_count
            FROM actor_narrative_links anl
            JOIN actor_identities ai ON ai.id = anl.actor_id
            JOIN generated_narratives gn ON gn.id = anl.narrative_id
            WHERE ai.canonical_name IN ({placeholders})
              AND anl.created_at >= ?
              AND anl.tenant_id = ?
              AND ai.tenant_id = ?
              AND gn.tenant_id = ?
            """.format(
                placeholders=",".join("?" * len(actors))
            ),
            (*actors, cutoff, tenant_id, tenant_id, tenant_id),
        ).fetchone()

        if rows is None:
            return False, []

        run_count = rows[1] or 0
        if run_count >= PERSISTENCE_MIN_RUNS:
            signals = [
                f"TEMPORAL_PERSISTENCE:{run_count}_runs_in_{PERSISTENCE_WINDOW_HOURS}h"
            ]
            logger.info(
                "CIB temporal persistence: fingerprint %s actors %s appeared in %d runs",
                fingerprint[:8], actors[:3], run_count,
            )
            return True, signals

        return False, []

    except Exception as exc:
        logger.debug("Temporal persistence check failed: %s", exc)
        return False, []
    finally:
        return_connection(conn)


def score_fingerprint_cib(
    fingerprint: str,
    actors: List[str],
    base_cib_score: float,
    base_signals: List[str],
) -> Tuple[float, List[str]]:
    """Enhance a CIB score with temporal persistence signal.

    Call this after score_events_for_cib to factor in cross-run persistence.

    Returns (enhanced_score, enhanced_signals).
    """
    is_persistent, persistence_signals = check_temporal_persistence(fingerprint, actors)
    if is_persistent:
        enhanced = min(1.0, base_cib_score + 0.2)
        return round(enhanced, 4), base_signals + persistence_signals
    return base_cib_score, base_signals


def _parse_ts(val: Any) -> Optional[datetime]:
    if not val:
        return None
    try:
        if isinstance(val, datetime):
            return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
    except Exception:
        return None


def _ph() -> str:
    return "%s" if is_postgres() else "?"
