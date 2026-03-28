"""NTI Signal Transforms — named, versioned, auditable pipeline steps.

Each transform takes raw observed data and returns an NTISignal with:
  - normalized value (0.0–1.0, where 1.0 = maximum threat contribution)
  - confidence (0.0–1.0, how reliable this signal is given available data)
  - present flag (was this data available at all?)
  - human-readable description of the signal's meaning

No external indices. No third-party ratings. Every signal is derived from
behavioral observations made by the platform itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class NTISignal:
    name: str
    raw_value: Any
    normalized: float       # 0.0 – 1.0
    confidence: float       # 0.0 – 1.0  (how reliable this reading is)
    present: bool           # was data available?
    description: str        # analyst-readable explanation


# ── Individual transforms ──────────────────────────────────────────────────────

def cib_transform(cib_score: Optional[float]) -> NTISignal:
    """Coordinated Inauthentic Behavior score.

    Already normalized 0–1 by the CIB detector. Higher = more coordination.
    Confidence is high when a score exists (detector ran), low when absent.
    """
    if cib_score is None:
        return NTISignal(
            name="cib",
            raw_value=None,
            normalized=0.0,
            confidence=0.0,
            present=False,
            description="CIB scan not run for this cluster",
        )
    norm = max(0.0, min(1.0, cib_score))
    return NTISignal(
        name="cib",
        raw_value=round(cib_score, 4),
        normalized=norm,
        confidence=0.95,
        present=True,
        description=f"Cross-platform coordination score {cib_score:.2f} — "
                    + ("HIGH sync detected" if cib_score >= 0.6
                       else "MODERATE sync detected" if cib_score >= 0.3
                       else "low coordination"),
    )


def velocity_transform(velocity_multiplier: Optional[float]) -> NTISignal:
    """Narrative velocity relative to rolling baseline.

    Multiplier >1 means faster than normal. Clamped to [0, 5×] then normalized.
    A 5× spike → 1.0. Baseline (1×) → 0.2. Slow decay (<0.5×) → 0.0.
    """
    if velocity_multiplier is None:
        return NTISignal(
            name="velocity",
            raw_value=None,
            normalized=0.0,
            confidence=0.0,
            present=False,
            description="Velocity data not available",
        )
    clamped = max(0.0, min(5.0, velocity_multiplier))
    norm = clamped / 5.0
    return NTISignal(
        name="velocity",
        raw_value=round(velocity_multiplier, 4),
        normalized=round(norm, 4),
        confidence=0.85,
        present=True,
        description=f"Spread velocity {velocity_multiplier:.2f}× baseline — "
                    + ("rapid acceleration" if velocity_multiplier >= 2.0
                       else "above baseline" if velocity_multiplier >= 1.2
                       else "normal pace"),
    )


def source_unreliability_transform(source_tiers: Optional[Dict[str, str]]) -> NTISignal:
    """Inverse of source reliability — measures how untrustworthy the origin pool is.

    Tiers: HIGH → 0.0 contribution, MEDIUM → 0.4, LOW → 0.9, UNKNOWN → 0.6.
    Averaged across all sources in the cluster.
    """
    _tier_score = {"HIGH": 0.0, "MEDIUM": 0.4, "LOW": 0.9, "UNKNOWN": 0.6}

    if not source_tiers:
        return NTISignal(
            name="source_unreliability",
            raw_value=None,
            normalized=0.0,           # unknown = no contribution (not misleading mid-point)
            confidence=0.0,
            present=False,
            description="Source reliability not yet scored — signal absent",
        )

    scores = [_tier_score.get(tier, 0.6) for tier in source_tiers.values()]
    avg = sum(scores) / len(scores)
    tier_counts: Dict[str, int] = {}
    for t in source_tiers.values():
        tier_counts[t] = tier_counts.get(t, 0) + 1
    summary = ", ".join(f"{v}×{k}" for k, v in tier_counts.items())

    return NTISignal(
        name="source_unreliability",
        raw_value={"tiers": dict(source_tiers), "avg_unreliability": round(avg, 4)},
        normalized=round(avg, 4),
        confidence=0.80,
        present=True,
        description=f"Source pool unreliability {avg:.2f} ({summary})",
    )


def actor_risk_transform(actor_registry_scores: Optional[List[Dict[str, Any]]]) -> NTISignal:
    """Behavioral actor risk — derived entirely from internal, observed signals.

    Replaces the V-Party dependency with signals computed from the actor registry:
      - risk_score (0–1): accumulated from narrative count + CIB flagging history
      - cib_count: number of coordination-flagged appearances
      - platform_count: cross-platform presence (coordination proxy)
      - appearance_count: persistence proxy

    Composite = 0.50 * risk_score
              + 0.30 * cib_ratio        (cib_count / max(appearance_count, 1), capped at 1)
              + 0.20 * platform_spread  (platform_count / 5, capped at 1)

    Takes the maximum composite across all actors in the cluster.
    """
    if not actor_registry_scores:
        return NTISignal(
            name="actor_risk",
            raw_value=None,
            normalized=0.0,
            confidence=0.0,
            present=False,
            description="No known actors detected in this cluster",
        )

    best_score = 0.0
    best_actor = ""
    for a in actor_registry_scores:
        risk_score      = float(a.get("risk_score") or 0.0)
        cib_count       = float(a.get("cib_count") or 0.0)
        appearance      = max(float(a.get("appearance_count") or 1.0), 1.0)
        platform_count  = float(len(a.get("platforms") or []) or a.get("platform_count") or 1.0)

        cib_ratio       = min(1.0, cib_count / appearance)
        platform_spread = min(1.0, platform_count / 5.0)

        composite = (0.50 * risk_score) + (0.30 * cib_ratio) + (0.20 * platform_spread)
        if composite > best_score:
            best_score = composite
            best_actor = a.get("canonical_name") or a.get("canonical") or a.get("name", "Unknown")

    norm = max(0.0, min(1.0, best_score))
    return NTISignal(
        name="actor_risk",
        raw_value={"top_actor": best_actor, "composite_score": round(best_score, 4)},
        normalized=round(norm, 4),
        confidence=0.80,
        present=True,
        description=f"Highest behavioral risk actor: {best_actor} (score {best_score:.2f})",
    )


def platform_spread_transform(platform_count: Optional[int], max_platforms: int = 6) -> NTISignal:
    """Cross-platform penetration — how many distinct platforms carry this narrative.

    Normalized against max_platforms (default 6). Multi-platform spread indicates
    coordinated amplification beyond organic sharing.
    """
    if platform_count is None:
        return NTISignal(
            name="platform_spread",
            raw_value=None,
            normalized=0.0,
            confidence=0.0,
            present=False,
            description="Platform spread data not available",
        )
    norm = min(1.0, platform_count / max(1, max_platforms))
    return NTISignal(
        name="platform_spread",
        raw_value=platform_count,
        normalized=round(norm, 4),
        confidence=0.80,
        present=True,
        description=f"Active on {platform_count} platform(s) — "
                    + ("wide penetration" if platform_count >= 4
                       else "moderate spread" if platform_count >= 2
                       else "single platform"),
    )


def persistence_transform(
    first_seen: Optional[datetime],
    last_seen: Optional[datetime],
    total_posts: Optional[int],
) -> NTISignal:
    """Narrative persistence — how long and how consistently this narrative has run.

    Score combines age (days active) and volume (total posts), normalized.
    Long-running, high-volume narratives score higher — they're harder to counter.
    """
    if first_seen is None or last_seen is None or total_posts is None:
        return NTISignal(
            name="persistence",
            raw_value=None,
            normalized=0.0,
            confidence=0.0,
            present=False,
            description="Persistence data not available (new narrative)",
        )

    # Ensure timezone-aware for subtraction
    if first_seen.tzinfo is None:
        first_seen = first_seen.replace(tzinfo=timezone.utc)
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)

    age_days = max(0, (last_seen - first_seen).total_seconds() / 86400)
    # age: 30+ days → 1.0; normalize posts: 500+ → 1.0
    age_norm   = min(1.0, age_days / 30.0)
    posts_norm = min(1.0, (total_posts or 0) / 500.0)
    norm = 0.5 * age_norm + 0.5 * posts_norm

    return NTISignal(
        name="persistence",
        raw_value={"age_days": round(age_days, 1), "total_posts": total_posts},
        normalized=round(norm, 4),
        confidence=0.70,
        present=True,
        description=f"Running {age_days:.0f} days, {total_posts} total posts — "
                    + ("entrenched narrative" if norm >= 0.6
                       else "developing narrative" if norm >= 0.3
                       else "emerging narrative"),
    )


def recency_decay_transform(hours_since_last_activity: Optional[float]) -> NTISignal:
    """Recency decay multiplier — degrades NTI score for narratives that have gone quiet.

    A narrative with no new activity for 48h+ is less immediately threatening.
    This produces a multiplier (0–1) that is applied to the final NTI score.

    Decay schedule:
      0–24h   → 1.00  (no decay, fully active)
      24–48h  → 0.90  (slight cooling)
      48–72h  → 0.75  (moderately stale)
      72h–7d  → linear decay to 0.40
      7d+     → 0.25  (near-dormant, still non-zero in case it resurges)
    """
    if hours_since_last_activity is None:
        return NTISignal(
            name="recency_decay",
            raw_value=None,
            normalized=1.0,   # unknown recency → assume active, no penalty
            confidence=0.0,
            present=False,
            description="Recency data not available — no decay applied",
        )

    h = max(0.0, hours_since_last_activity)

    if h <= 24.0:
        multiplier = 1.00
        label = "active (last 24h)"
    elif h <= 48.0:
        multiplier = 0.90
        label = "cooling (24–48h since last activity)"
    elif h <= 72.0:
        multiplier = 0.75
        label = "stale (48–72h since last activity)"
    elif h <= 168.0:  # up to 7 days
        # linear decay: 0.75 at 72h → 0.40 at 168h
        progress = (h - 72.0) / (168.0 - 72.0)
        multiplier = 0.75 - progress * 0.35
        label = f"declining ({h:.0f}h since last activity)"
    else:
        multiplier = 0.25
        label = f"near-dormant ({h / 24:.1f} days since last activity)"

    return NTISignal(
        name="recency_decay",
        raw_value=round(h, 1),
        normalized=round(max(0.25, min(1.0, multiplier)), 4),
        confidence=0.90,
        present=True,
        description=f"Recency decay ×{multiplier:.2f} — {label}",
    )


# ── Transform registry — all known signals in canonical order ─────────────────

SIGNAL_NAMES: List[str] = [
    "cib",
    "velocity",
    "source_unreliability",
    "actor_risk",
    "platform_spread",
    "persistence",
    "recency_decay",
]
