"""Campaign Attribution Engine — Palantir-grade narrative campaign tracking.

What this does:
  - Groups narratives with similar fingerprints into persistent campaigns
  - Identifies which actor cluster drives each campaign
  - Tracks campaign lifecycle: EMERGING → ACTIVE → DECLINING → DORMANT
  - Predicts next activity peak based on historical inter-run intervals
  - Generates analyst-readable attribution strings

The key insight: a single narrative is a data point. A campaign is a pattern.
When this system says "this is run #4 of Actor Group X — their last 3 campaigns
peaked at T+48h — you have ~36 hours", that is actionable intelligence.

Storage:
  - campaign_profiles table (migration 0016)
  - Each narrative can be linked to a campaign via campaign_id column
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause

logger = get_logger("campaign_tracker")


# ── Data models ───────────────────────────────────────────────────────────────

@dataclass
class CampaignProfile:
    campaign_id: str
    title: str
    status: str                         # EMERGING / ACTIVE / DECLINING / DORMANT
    risk_score: float                   # max NTI across constituent narratives
    risk_tier: str                      # inherited from highest NTI tier
    narrative_count: int
    actor_fingerprint: str              # hash of dominant actor cluster
    top_actors: List[str]
    platforms: List[str]
    first_seen: datetime
    last_seen: datetime
    run_intervals_hours: List[float]    # gaps between recurrence peaks
    predicted_next_peak: Optional[datetime]
    attribution: str                    # analyst-readable attribution string


@dataclass
class NarrativeRecord:
    """Minimal representation of a narrative for campaign analysis."""
    narrative_id: str
    title: str
    fingerprint: str
    actors: List[str]
    platforms: List[str]
    risk_level: str
    nti_score: float
    nti_tier: str
    created_at: datetime


# ── Fingerprint similarity ─────────────────────────────────────────────────────

def _fingerprint_similarity(fp1: str, fp2: str) -> float:
    """Compute Jaccard similarity between two fingerprint strings.

    Fingerprints are space- or comma-separated keyword tokens.
    Returns 0.0–1.0; values ≥ 0.40 indicate same campaign theme.
    """
    if not fp1 or not fp2:
        return 0.0
    sep = "," if "," in fp1 else " "
    s1 = set(fp1.lower().split(sep))
    s2 = set(fp2.lower().split(sep))
    if not s1 or not s2:
        return 0.0
    intersection = len(s1 & s2)
    union = len(s1 | s2)
    return intersection / union if union > 0 else 0.0


_CAMPAIGN_SIMILARITY_THRESHOLD = 0.40


def _group_by_campaign(
    narratives: List[NarrativeRecord],
) -> Dict[str, List[NarrativeRecord]]:
    """Union-Find grouping of narratives into campaigns by fingerprint similarity.

    Two narratives belong to the same campaign if their fingerprint similarity
    ≥ CAMPAIGN_SIMILARITY_THRESHOLD (0.40).
    """
    n = len(narratives)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(n):
        for j in range(i + 1, n):
            sim = _fingerprint_similarity(
                narratives[i].fingerprint, narratives[j].fingerprint
            )
            if sim >= _CAMPAIGN_SIMILARITY_THRESHOLD:
                union(i, j)

    groups: Dict[int, List[NarrativeRecord]] = {}
    for i, narr in enumerate(narratives):
        root = find(i)
        groups.setdefault(root, []).append(narr)

    # Use a stable campaign_id based on the earliest narrative's fingerprint
    result: Dict[str, List[NarrativeRecord]] = {}
    for group in groups.values():
        group.sort(key=lambda r: r.created_at)
        seed_fp = group[0].fingerprint or group[0].narrative_id
        campaign_id = "cmp_" + hashlib.md5(seed_fp.encode()).hexdigest()[:10]
        result[campaign_id] = group
    return result


# ── Lifecycle classification ───────────────────────────────────────────────────

def _campaign_status(narratives: List[NarrativeRecord], now: datetime) -> str:
    """Classify campaign lifecycle status from its activity pattern."""
    if not narratives:
        return "DORMANT"

    latest = max(n.created_at for n in narratives)
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)

    age_hours = (now - latest).total_seconds() / 3600
    count = len(narratives)

    if age_hours < 6 and count <= 2:
        return "EMERGING"
    if age_hours < 24:
        return "ACTIVE"
    if age_hours < 72:
        return "DECLINING"
    return "DORMANT"


# ── Peak prediction ────────────────────────────────────────────────────────────

def _predict_next_peak(
    narratives: List[NarrativeRecord],
    now: datetime,
) -> Tuple[Optional[datetime], List[float]]:
    """Predict next activity peak from historical inter-run intervals.

    Algorithm:
      1. Sort narrative creation times
      2. Compute gaps between consecutive peaks (hours)
      3. Use trimmed mean of intervals as predicted interval
      4. Add to most recent observation

    Returns (predicted_datetime, interval_list).
    """
    if len(narratives) < 2:
        return None, []

    times = sorted(
        n.created_at.replace(tzinfo=timezone.utc) if n.created_at.tzinfo is None else n.created_at
        for n in narratives
    )
    intervals = [
        (times[i + 1] - times[i]).total_seconds() / 3600
        for i in range(len(times) - 1)
    ]

    # Filter out noise (gaps < 1h or > 30 days)
    valid = [h for h in intervals if 1.0 <= h <= 720.0]
    if not valid:
        return None, intervals

    # Trimmed mean: drop top and bottom 10% if enough data
    if len(valid) >= 5:
        trim = max(1, len(valid) // 10)
        valid_sorted = sorted(valid)
        valid = valid_sorted[trim:-trim]

    avg_interval = sum(valid) / len(valid)
    last = times[-1]
    predicted = last + timedelta(hours=avg_interval)
    return predicted, intervals


# ── Attribution string generator ──────────────────────────────────────────────

def _build_attribution(
    campaign_id: str,
    narratives: List[NarrativeRecord],
    predicted_next_peak: Optional[datetime],
    now: datetime,
) -> str:
    """Generate analyst-readable campaign attribution string."""
    count = len(narratives)
    actors = list({a for n in narratives for a in n.actors})[:3]
    platforms = list({p for n in narratives for p in n.platforms})

    actor_str = (
        f"Actor cluster: {', '.join(actors)}" if actors else "Unattributed actor cluster"
    )
    platform_str = f"via {', '.join(platforms)}" if platforms else "unknown platforms"

    lines = [
        f"Campaign {campaign_id[-6:].upper()} — run #{count}",
        f"{actor_str} | {platform_str}",
    ]

    if predicted_next_peak and predicted_next_peak > now:
        hours_to_peak = (predicted_next_peak - now).total_seconds() / 3600
        lines.append(
            f"Predicted next peak in {hours_to_peak:.0f}h "
            f"({predicted_next_peak.strftime('%Y-%m-%d %H:%M UTC')})"
        )
    elif count >= 3:
        lines.append("Pattern recurring — no confident peak prediction")

    return " | ".join(lines)


# ── Actor fingerprint ─────────────────────────────────────────────────────────

def _actor_fingerprint(narratives: List[NarrativeRecord]) -> Tuple[str, List[str]]:
    """Compute a stable fingerprint for the dominant actor cluster.

    Returns (fingerprint_hash, sorted_top_actors_list).
    """
    actor_freq: Dict[str, int] = {}
    for n in narratives:
        for a in n.actors:
            actor_freq[a] = actor_freq.get(a, 0) + 1

    # Top actors by frequency
    top = sorted(actor_freq.items(), key=lambda x: x[1], reverse=True)[:5]
    top_actors = [a for a, _ in top]
    fingerprint = hashlib.md5("|".join(sorted(top_actors)).encode()).hexdigest()[:12]
    return fingerprint, top_actors


# ── Main API ──────────────────────────────────────────────────────────────────

def detect_campaigns(
    narratives: List[NarrativeRecord],
    now: Optional[datetime] = None,
) -> List[CampaignProfile]:
    """Detect and profile campaigns from a list of narrative records.

    Args:
        narratives: Recent narrative records (typically last 30 days).
        now:        Reference datetime for lifecycle classification.

    Returns:
        List of CampaignProfile objects, sorted by risk_score descending.
    """
    if not narratives:
        return []

    now = now or datetime.now(tz=timezone.utc)
    groups = _group_by_campaign(narratives)
    profiles: List[CampaignProfile] = []

    for campaign_id, members in groups.items():
        status = _campaign_status(members, now)
        predicted, intervals = _predict_next_peak(members, now)
        actor_fp, top_actors = _actor_fingerprint(members)
        platforms = list({p for n in members for p in n.platforms})

        max_nti = max((n.nti_score for n in members), default=0.0)
        # Risk tier from highest-NTI member
        risk_tier = next(
            (n.nti_tier for n in sorted(members, key=lambda x: x.nti_score, reverse=True)),
            "LOW",
        )
        attribution = _build_attribution(campaign_id, members, predicted, now)

        first_seen = min(
            n.created_at.replace(tzinfo=timezone.utc) if n.created_at.tzinfo is None else n.created_at
            for n in members
        )
        last_seen = max(
            n.created_at.replace(tzinfo=timezone.utc) if n.created_at.tzinfo is None else n.created_at
            for n in members
        )

        profiles.append(CampaignProfile(
            campaign_id=campaign_id,
            title=members[-1].title or f"Campaign {campaign_id[-6:].upper()}",
            status=status,
            risk_score=round(max_nti, 2),
            risk_tier=risk_tier,
            narrative_count=len(members),
            actor_fingerprint=actor_fp,
            top_actors=top_actors,
            platforms=platforms,
            first_seen=first_seen,
            last_seen=last_seen,
            run_intervals_hours=[round(h, 1) for h in intervals],
            predicted_next_peak=predicted,
            attribution=attribution,
        ))

    return sorted(profiles, key=lambda p: p.risk_score, reverse=True)


def attribute_narrative(
    fingerprint: str,
    actors: List[str],
    recent_narratives: List[NarrativeRecord],
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Attribute a single new narrative to an existing campaign if one matches.

    Returns the attribution string if a match is found, None if this appears
    to be a new/standalone narrative.
    """
    now = now or datetime.now(tz=timezone.utc)
    if not recent_narratives:
        return None

    best_sim = 0.0
    best_group: List[NarrativeRecord] = []

    groups = _group_by_campaign(recent_narratives)
    for campaign_id, members in groups.items():
        for member in members:
            sim = _fingerprint_similarity(fingerprint, member.fingerprint)
            if sim > best_sim:
                best_sim = sim
                best_group = members

    if best_sim < _CAMPAIGN_SIMILARITY_THRESHOLD or not best_group:
        return None

    predicted, _ = _predict_next_peak(best_group, now)
    return _build_attribution(
        "cmp_" + hashlib.md5((best_group[0].fingerprint or "").encode()).hexdigest()[:10],
        best_group,
        predicted,
        now,
    )


# ── DB persistence ────────────────────────────────────────────────────────────

def persist_campaigns(profiles: List[CampaignProfile]) -> None:
    """Upsert campaign profiles into the campaign_profiles table."""
    if not profiles:
        return
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            for p in profiles:
                execute(
                    conn,
                    f"""
                    INSERT INTO campaign_profiles
                        (campaign_id, title, status, risk_score, risk_tier,
                         narrative_count, actor_fingerprint, top_actors, platforms,
                         first_seen, last_seen, run_intervals_hours,
                         predicted_next_peak, attribution, updated_at, tenant_id)
                    VALUES ({','.join([ph]*16)})
                    ON CONFLICT(tenant_id, campaign_id) DO UPDATE SET
                        title=excluded.title, status=excluded.status,
                        risk_score=excluded.risk_score, risk_tier=excluded.risk_tier,
                        narrative_count=excluded.narrative_count,
                        actor_fingerprint=excluded.actor_fingerprint,
                        top_actors=excluded.top_actors, platforms=excluded.platforms,
                        last_seen=excluded.last_seen,
                        run_intervals_hours=excluded.run_intervals_hours,
                        predicted_next_peak=excluded.predicted_next_peak,
                        attribution=excluded.attribution,
                        updated_at=excluded.updated_at
                    """,
                    (
                        p.campaign_id, p.title, p.status, p.risk_score, p.risk_tier,
                        p.narrative_count,
                        p.actor_fingerprint,
                        json.dumps(p.top_actors),
                        json.dumps(p.platforms),
                        p.first_seen.isoformat(),
                        p.last_seen.isoformat(),
                        json.dumps(p.run_intervals_hours),
                        p.predicted_next_peak.isoformat() if p.predicted_next_peak else None,
                        p.attribution,
                        datetime.now(tz=timezone.utc).isoformat(),
                        get_tenant_id(),
                    ),
                )
            conn.commit()
            logger.info("Persisted %d campaign profiles", len(profiles))
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.warning("Failed to persist campaigns: %s", exc)


def load_recent_narrative_records(days_back: int = 30) -> List[NarrativeRecord]:
    """Load recent narrative records from DB for campaign detection."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        cutoff = (datetime.now(tz=timezone.utc) - timedelta(days=days_back)).isoformat()
        conn = connect()
        try:
            gn_clause, gn_params = tenant_clause("gn", placeholder=ph)
            ns_clause, ns_params = tenant_clause(placeholder=ph)
            rows = execute(
                conn,
                f"""
                SELECT
                    gn.id            AS narrative_id,
                    gn.label         AS title,
                    gn.risk_level,
                    gn.created_at,
                    gn.actors_json,
                    gn.posts_json,
                    ns.nti_score,
                    ns.tier         AS nti_tier
                FROM generated_narratives gn
                LEFT JOIN (
                    SELECT narrative_id, nti_score, tier,
                           ROW_NUMBER() OVER (PARTITION BY narrative_id ORDER BY computed_at DESC) rn
                    FROM nti_scores
                    WHERE {ns_clause}
                ) ns ON ns.narrative_id = CAST(gn.id AS TEXT) AND ns.rn = 1
                WHERE gn.created_at >= {ph} AND {gn_clause}
                ORDER BY gn.created_at DESC
                LIMIT 500
                """,
                (*ns_params, cutoff, *gn_params),
            ).fetchall()
        finally:
            return_connection(conn)

        records = []
        for r in (rows or []):
            try:
                created = r["created_at"]
                if isinstance(created, str):
                    created = datetime.fromisoformat(created.replace("Z", "+00:00"))
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                actors = json.loads(r["actors_json"] or "[]") if r["actors_json"] else []
                posts = json.loads(r["posts_json"] or "[]") if r["posts_json"] else []
                title = (r["title"] or "")[:80]
                fingerprint = _derive_fingerprint(title, posts, actors)
                records.append(NarrativeRecord(
                    narrative_id=str(r["narrative_id"]),
                    title=title,
                    fingerprint=fingerprint,
                    actors=actors[:10],
                    platforms=[],
                    risk_level=r["risk_level"] or "LOW",
                    nti_score=float(r["nti_score"] or 0.0),
                    nti_tier=r["nti_tier"] or "LOW",
                    created_at=created,
                ))
            except Exception:
                continue
        return records
    except Exception as exc:
        logger.debug("load_recent_narrative_records failed: %s", exc)
        return []


def _derive_fingerprint(title: str, posts: List[str], actors: List[str]) -> str:
    """Build a stable fallback fingerprint from the current narrative payload."""
    tokens: list[str] = []
    for value in [title, *(posts[:3] if posts else []), *actors[:5]]:
        for token in str(value or "").lower().replace(",", " ").split():
            cleaned = "".join(ch for ch in token if ch.isalnum())
            if len(cleaned) >= 4:
                tokens.append(cleaned)
    seen = []
    for token in tokens:
        if token not in seen:
            seen.append(token)
    return " ".join(seen[:12])


def get_active_campaigns(limit: int = 20) -> List[Dict[str, Any]]:
    """Fetch active/emerging campaigns from DB for API and dashboard."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres

        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            t_clause, t_params = tenant_clause(placeholder=ph)
            rows = execute(
                conn,
                f"""
                SELECT * FROM campaign_profiles
                WHERE status IN ('ACTIVE', 'EMERGING') AND {t_clause}
                ORDER BY risk_score DESC
                LIMIT {ph}
                """,
                (*t_params, limit),
            ).fetchall()
        finally:
            return_connection(conn)

        result = []
        for r in (rows or []):
            d = dict(r)
            d["top_actors"] = json.loads(d.get("top_actors") or "[]")
            d["platforms"] = json.loads(d.get("platforms") or "[]")
            d["run_intervals_hours"] = json.loads(d.get("run_intervals_hours") or "[]")
            result.append(d)
        return result
    except Exception as exc:
        logger.debug("get_active_campaigns failed: %s", exc)
        return []


def run_campaign_detection(days_back: int = 30) -> Dict[str, Any]:
    """Full campaign detection cycle: load → detect → persist → return summary."""
    narratives = load_recent_narrative_records(days_back=days_back)
    if not narratives:
        return {"status": "no_data", "campaigns": 0}

    profiles = detect_campaigns(narratives)
    persist_campaigns(profiles)

    summary = {
        "status": "ok",
        "narratives_analyzed": len(narratives),
        "campaigns_detected": len(profiles),
        "active": sum(1 for p in profiles if p.status == "ACTIVE"),
        "emerging": sum(1 for p in profiles if p.status == "EMERGING"),
        "declining": sum(1 for p in profiles if p.status == "DECLINING"),
        "dormant": sum(1 for p in profiles if p.status == "DORMANT"),
        "critical_campaigns": sum(1 for p in profiles if p.risk_tier == "CRITICAL"),
        "top_threat": profiles[0].attribution if profiles else None,
    }
    logger.info(
        "Campaign detection: %d campaigns from %d narratives — "
        "%d active, %d emerging, %d CRITICAL",
        summary["campaigns_detected"], summary["narratives_analyzed"],
        summary["active"], summary["emerging"], summary["critical_campaigns"],
    )
    return summary
