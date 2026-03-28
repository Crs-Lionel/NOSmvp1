"""Actor Registry — persistent actor identity across platforms and narrative runs.

Responsibilities:
  1. Canonical name resolution  — normalise raw extracted names, deduplicate
     variants ("Donald Trump", "Trump", "D. Trump" → "donald trump")
  2. Persistent identity          — upsert actor_identities rows
  3. Narrative link recording     — insert actor_narrative_links
  4. Risk scoring                 — frequency × platform reach × CIB involvement
  5. History queries              — which narratives has an actor appeared in?

Risk score formula (0–100):
    base = narrative_count * 2       (max ~40 at 20 appearances)
    cib_bonus = cib_count * 10       (each CIB flag adds 10 pts)
    score = min(100, base + cib_bonus)

Risk tiers:
    0–24   LOW
    25–49  MEDIUM
    50–74  HIGH
    75–100 CRITICAL
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection

logger = get_logger("actor_registry")

# ── Name normalisation ────────────────────────────────────────────────────────

_HONORIFICS = re.compile(
    r"\b(mr|mrs|ms|dr|prof|gen|col|senator|president|minister|pm|sec|secretary)\b\.?",
    re.IGNORECASE,
)
_PUNCTUATION = re.compile(r"[^a-z0-9\s]")
_WHITESPACE = re.compile(r"\s+")


def _canonical(name: str) -> str:
    """Normalise a raw actor name to a stable canonical key."""
    s = name.lower().strip()
    s = _HONORIFICS.sub("", s)
    s = _PUNCTUATION.sub("", s)
    s = _WHITESPACE.sub(" ", s).strip()
    return s


# ── Risk scoring ──────────────────────────────────────────────────────────────

def _compute_risk(narrative_count: int, cib_count: int) -> Tuple[float, str]:
    """Return (risk_score 0–100, risk_tier)."""
    score = min(100.0, narrative_count * 2.0 + cib_count * 10.0)
    if score >= 75:
        tier = "CRITICAL"
    elif score >= 50:
        tier = "HIGH"
    elif score >= 25:
        tier = "MEDIUM"
    else:
        tier = "LOW"
    return round(score, 2), tier


# ── Core registry operations ──────────────────────────────────────────────────

def upsert_actors(
    raw_names: List[str],
    narrative_id: int,
    narrative_risk: str = "LOW",
    platform: Optional[str] = None,
    cib_flagged: bool = False,
) -> List[int]:
    """Upsert actor identities and record narrative links.

    Args:
        raw_names:       Raw actor names extracted by actor_detector.
        narrative_id:    ID of the generated_narratives record.
        narrative_risk:  Risk level of the narrative (propagated to link).
        platform:        Platform hint for the narrative (may be None).
        cib_flagged:     Whether any CIB signal was detected in this cluster.

    Returns:
        List of actor_identities IDs that were upserted.
    """
    if not raw_names:
        return []

    conn = connect()
    actor_ids: List[int] = []
    now = datetime.now(timezone.utc).isoformat()

    try:
        for raw in raw_names:
            if not raw or not raw.strip():
                continue
            canonical = _canonical(raw)
            if not canonical:
                continue

            # ── Upsert identity ────────────────────────────────────────────
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, aliases, platforms, narrative_count, cib_count "
                "FROM actor_identities WHERE canonical_name = ? AND tenant_id = ? LIMIT 1",
                (canonical, get_tenant_id()),
            )
            row = cursor.fetchone()

            if row:
                actor_id = row[0]
                aliases: list = json.loads(row[1] or "[]")
                platforms_list: list = json.loads(row[2] or "[]")
                narrative_count: int = row[3]
                cib_count: int = row[4]

                # Accumulate aliases
                if raw not in aliases:
                    aliases.append(raw)
                if platform and platform not in platforms_list:
                    platforms_list.append(platform)

                new_narrative_count = narrative_count + 1
                new_cib_count = cib_count + (1 if cib_flagged else 0)
                risk_score, risk_tier = _compute_risk(new_narrative_count, new_cib_count)

                cursor.execute(
                    """
                    UPDATE actor_identities
                    SET aliases=?, platforms=?, last_seen=?,
                        narrative_count=?, cib_count=?,
                        risk_score=?, risk_tier=?
                    WHERE id=?
                    """,
                    (
                        json.dumps(aliases),
                        json.dumps(platforms_list),
                        now,
                        new_narrative_count,
                        new_cib_count,
                        risk_score,
                        risk_tier,
                        actor_id,
                    ),
                )
            else:
                aliases = [raw]
                platforms_list = [platform] if platform else []
                risk_score, risk_tier = _compute_risk(1, 1 if cib_flagged else 0)

                cursor.execute(
                    """
                    INSERT INTO actor_identities
                    (canonical_name, aliases, platforms, first_seen, last_seen,
                     narrative_count, cib_count, risk_score, risk_tier, tenant_id)
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        canonical,
                        json.dumps(aliases),
                        json.dumps(platforms_list),
                        now,
                        now,
                        1,
                        1 if cib_flagged else 0,
                        risk_score,
                        risk_tier,
                        get_tenant_id(),
                    ),
                )
                actor_id = cursor.lastrowid

            actor_ids.append(actor_id)

            # ── Narrative link ─────────────────────────────────────────────
            try:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO actor_narrative_links
                    (actor_id, narrative_id, raw_name, narrative_risk, created_at, tenant_id)
                    VALUES (?,?,?,?,?,?)
                    """,
                    (actor_id, narrative_id, raw, narrative_risk, now, get_tenant_id()),
                )
            except Exception as link_exc:
                logger.debug("Actor link insert skipped: %s", link_exc)

        conn.commit()
    except Exception as exc:
        logger.error("Actor registry upsert failed: %s", exc, exc_info=True)
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        return_connection(conn)

    return actor_ids


def get_actor_history(canonical_name: str, limit: int = 20) -> List[Dict]:
    """Return the most recent narratives an actor appeared in.

    Returns list of dicts: {narrative_id, narrative_risk, created_at, raw_name}.
    """
    conn = connect()
    try:
        ai_clause, ai_params = tenant_clause("ai")
        anl_clause, anl_params = tenant_clause("anl")
        rows = conn.execute(
            f"""
            SELECT anl.narrative_id, anl.narrative_risk, anl.created_at, anl.raw_name
            FROM actor_narrative_links anl
            JOIN actor_identities ai ON ai.id = anl.actor_id
            WHERE ai.canonical_name = ? AND {ai_clause} AND {anl_clause}
            ORDER BY anl.created_at DESC
            LIMIT ?
            """,
            (_canonical(canonical_name), *ai_params, *anl_params, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Actor history fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def get_high_risk_actors(min_tier: str = "HIGH", limit: int = 25) -> List[Dict]:
    """Return actors at or above the given risk tier, ordered by risk_score desc."""
    tier_order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    min_idx = tier_order.get(min_tier.upper(), 2)
    valid_tiers = [t for t, idx in tier_order.items() if idx >= min_idx]
    placeholders = ",".join("?" * len(valid_tiers))

    conn = connect()
    try:
        t_clause, t_params = tenant_clause()
        rows = conn.execute(
            f"""
            SELECT id, canonical_name, aliases, platforms, first_seen, last_seen,
                   narrative_count, cib_count, risk_score, risk_tier
            FROM actor_identities
            WHERE risk_tier IN ({placeholders}) AND {t_clause}
            ORDER BY risk_score DESC
            LIMIT ?
            """,
            (*valid_tiers, *t_params, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("High-risk actor fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)


def get_actor_by_name(name: str) -> Optional[Dict]:
    """Return actor identity record for a canonical or raw name."""
    canonical = _canonical(name)
    conn = connect()
    try:
        t_clause, t_params = tenant_clause()
        row = conn.execute(
            f"SELECT * FROM actor_identities WHERE canonical_name = ? AND {t_clause} LIMIT 1",
            (canonical, *t_params),
        ).fetchone()
        if row:
            return dict(row)
        return None
    except Exception:
        return None
    finally:
        return_connection(conn)


def get_actors_by_names(raw_names: List[str]) -> List[Dict]:
    """Return actor registry records for a list of raw names (best-effort match).

    Used by the NTI pipeline to supply behavioral actor_risk scores without
    any external index. Unresolved names are silently skipped.
    """
    if not raw_names:
        return []
    results = []
    seen_ids: set = set()
    for name in raw_names:
        if not name or not name.strip():
            continue
        record = get_actor_by_name(name)
        if record and record.get("id") not in seen_ids:
            seen_ids.add(record["id"])
            results.append(record)
    return results


def get_narrative_actors(narrative_id: int) -> List[Dict]:
    """Return all actors linked to a given narrative."""
    conn = connect()
    try:
        ai_clause, ai_params = tenant_clause("ai")
        anl_clause, anl_params = tenant_clause("anl")
        rows = conn.execute(
            f"""
            SELECT ai.id, ai.canonical_name, ai.risk_score, ai.risk_tier,
                   ai.narrative_count, ai.cib_count, anl.raw_name
            FROM actor_narrative_links anl
            JOIN actor_identities ai ON ai.id = anl.actor_id
            WHERE anl.narrative_id = ? AND {ai_clause} AND {anl_clause}
            ORDER BY ai.risk_score DESC
            """,
            (narrative_id, *ai_params, *anl_params),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Narrative actors fetch failed: %s", exc)
        return []
    finally:
        return_connection(conn)
