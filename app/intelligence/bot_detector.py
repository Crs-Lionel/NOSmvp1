"""Bot indicator signals — detect inauthentic/automated account behaviour.

Analyses event metadata to score accounts on bot-like behaviour patterns.
Used by CIB detector and actor registry to raise threat level for suspected
automated amplification campaigns.

Signals computed:
  1. Posting velocity     — posts per hour; human upper bound ~3/hour sustained
  2. Account age proxy    — username pattern entropy (generated names score lower)
  3. Follower ratio proxy — if follower/following data is available in metadata
  4. Content repetition  — identical or near-identical posts from same author
  5. Temporal regularity — posts at unnaturally regular intervals (cron-pattern)

Output: BotScore (0–1) with breakdown per signal.
  ≥ 0.70 → likely bot / coordinated account
  0.40–0.69 → suspicious
  < 0.40 → likely human

Does NOT make network calls.  All computation is purely local over the
event batch provided.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.services.logger import get_logger

logger = get_logger("bot_detector")

# ── Thresholds ─────────────────────────────────────────────────────────────────

_HIGH_VELOCITY_POSTS_PER_HOUR = 10.0      # posts/hour above this = bot signal
_HUMAN_MAX_POSTS_PER_HOUR = 3.0           # soft upper bound for humans
_REGULARITY_THRESHOLD = 0.85              # coefficient of variation below this = suspiciously regular
_REPETITION_THRESHOLD = 0.80              # cosine sim above this = near-duplicate content
_LOW_ENTROPY_USERNAME_THRESHOLD = 2.5     # bits per char below this = likely generated username


@dataclass
class BotSignal:
    name: str
    value: float      # 0–1 (1 = most bot-like)
    confidence: float # 0–1
    description: str


@dataclass
class BotScore:
    author: str
    score: float              # 0–1 composite
    tier: str                 # "BOT", "SUSPICIOUS", "HUMAN"
    signals: List[BotSignal] = field(default_factory=list)
    post_count: int = 0
    computed_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "author":       self.author,
            "score":        round(self.score, 3),
            "tier":         self.tier,
            "post_count":   self.post_count,
            "computed_at":  self.computed_at,
            "signals":      [
                {"name": s.name, "value": round(s.value, 3),
                 "confidence": round(s.confidence, 3), "description": s.description}
                for s in self.signals
            ],
        }


def score_author(
    author: str,
    events: List[Dict[str, Any]],
) -> BotScore:
    """Compute bot score for a single author given their recent events.

    Args:
        author: Username / author identifier.
        events: List of event dicts for this author. Each should have
                created_at, content/title, and optionally metadata.

    Returns:
        BotScore with composite 0–1 score and per-signal breakdown.
    """
    if not events:
        return BotScore(author=author, score=0.0, tier="HUMAN", post_count=0,
                        computed_at=datetime.now(timezone.utc).isoformat())

    signals: List[BotSignal] = []

    # 1. Posting velocity
    vel_signal = _velocity_signal(events)
    signals.append(vel_signal)

    # 2. Username entropy
    ent_signal = _username_entropy_signal(author)
    signals.append(ent_signal)

    # 3. Content repetition
    rep_signal = _repetition_signal(events)
    signals.append(rep_signal)

    # 4. Temporal regularity
    reg_signal = _regularity_signal(events)
    signals.append(reg_signal)

    # 5. Follower ratio (if metadata available)
    fol_signal = _follower_ratio_signal(events)
    if fol_signal:
        signals.append(fol_signal)

    # Composite: weighted average of present signals
    weights = {
        "velocity":          0.30,
        "username_entropy":  0.15,
        "content_repetition":0.30,
        "temporal_regularity":0.20,
        "follower_ratio":    0.20,
    }
    total_weight = 0.0
    weighted_sum = 0.0
    for sig in signals:
        w = weights.get(sig.name, 0.10)
        weighted_sum += sig.value * w * sig.confidence
        total_weight += w * sig.confidence

    composite = weighted_sum / total_weight if total_weight > 0 else 0.0
    composite = max(0.0, min(1.0, composite))

    tier = "BOT" if composite >= 0.70 else "SUSPICIOUS" if composite >= 0.40 else "HUMAN"

    return BotScore(
        author=author,
        score=round(composite, 3),
        tier=tier,
        signals=signals,
        post_count=len(events),
        computed_at=datetime.now(timezone.utc).isoformat(),
    )


def score_event_batch(events: List[Dict[str, Any]]) -> Dict[str, BotScore]:
    """Score all authors in a batch of events.

    Groups events by author, scores each, returns {author: BotScore}.
    Useful for running bot detection over a narrative cluster or ingestion batch.
    """
    by_author: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for ev in events:
        author = str(ev.get("author") or ev.get("username") or "unknown")
        by_author[author].append(ev)

    results: Dict[str, BotScore] = {}
    for author, author_events in by_author.items():
        if author == "unknown":
            continue
        results[author] = score_author(author, author_events)

    bot_count = sum(1 for s in results.values() if s.tier == "BOT")
    if bot_count:
        logger.info("Bot detection: %d/%d authors flagged as BOT", bot_count, len(results))

    return results


def get_top_bot_accounts(
    events: List[Dict[str, Any]],
    limit: int = 10,
    min_score: float = 0.40,
) -> List[BotScore]:
    """Return top suspected bot accounts from an event batch, sorted by score."""
    scores = score_event_batch(events)
    flagged = [s for s in scores.values() if s.score >= min_score]
    flagged.sort(key=lambda x: x.score, reverse=True)
    return flagged[:limit]


# ── Signal implementations ─────────────────────────────────────────────────────

def _parse_ts(ts: Any) -> Optional[datetime]:
    """Parse created_at to UTC datetime."""
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    try:
        from dateutil import parser as dp
        dt = dp.parse(str(ts))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _velocity_signal(events: List[Dict[str, Any]]) -> BotSignal:
    """Posts-per-hour velocity signal."""
    if len(events) < 2:
        return BotSignal("velocity", 0.0, 0.3, "Insufficient data for velocity")

    timestamps = sorted(t for t in (_parse_ts(e.get("created_at")) for e in events) if t)
    if len(timestamps) < 2:
        return BotSignal("velocity", 0.0, 0.3, "Timestamps missing")

    span_hours = (timestamps[-1] - timestamps[0]).total_seconds() / 3600.0
    if span_hours < 0.01:
        span_hours = 0.01

    posts_per_hour = len(timestamps) / span_hours

    # Normalise: 0 at 0 pph, 1.0 at HIGH_VELOCITY_POSTS_PER_HOUR
    normalized = min(1.0, posts_per_hour / _HIGH_VELOCITY_POSTS_PER_HOUR)
    confidence = min(1.0, len(timestamps) / 20)   # more posts = higher confidence

    desc = f"{posts_per_hour:.1f} posts/hour"
    if posts_per_hour >= _HIGH_VELOCITY_POSTS_PER_HOUR:
        desc += " — HIGH velocity (bot-level)"
    elif posts_per_hour >= _HUMAN_MAX_POSTS_PER_HOUR:
        desc += " — elevated velocity (suspicious)"

    return BotSignal("velocity", round(normalized, 3), round(confidence, 3), desc)


def _username_entropy_signal(username: str) -> BotSignal:
    """Username character entropy — generated/random names have lower entropy."""
    if not username or len(username) < 3:
        return BotSignal("username_entropy", 0.5, 0.2, "Username too short to analyse")

    # Remove common prefixes/suffixes that don't carry entropy
    clean = re.sub(r"[_\-\.\d]", "", username.lower())
    if not clean:
        # All digits/symbols = very bot-like
        return BotSignal("username_entropy", 0.9, 0.8, "Username is all digits/symbols")

    # Shannon entropy of character distribution
    freq: Dict[str, int] = {}
    for ch in clean:
        freq[ch] = freq.get(ch, 0) + 1
    total = len(clean)
    entropy = -sum((c / total) * math.log2(c / total) for c in freq.values())
    bits_per_char = entropy  # max for English text is ~4.7 bits

    # Low entropy = fewer unique chars = likely generated (e.g. "user12345abc")
    # Invert: low entropy → high bot score
    # Typical human usernames: 3–4+ bits/char
    # Generated: often 2.5 or below
    if bits_per_char >= 3.5:
        score = 0.1   # looks like a real word / human name
    elif bits_per_char >= _LOW_ENTROPY_USERNAME_THRESHOLD:
        score = 0.4   # borderline
    else:
        score = 0.75  # low entropy = likely generated

    # Extra signal: ends with long digit string (e.g. "user123456789")
    if re.search(r"\d{6,}$", username):
        score = min(1.0, score + 0.2)

    return BotSignal(
        "username_entropy",
        round(score, 3),
        0.6,
        f"{bits_per_char:.2f} bits/char entropy ({'low — likely generated' if score > 0.5 else 'normal'})",
    )


def _repetition_signal(events: List[Dict[str, Any]]) -> BotSignal:
    """Near-duplicate content repetition signal."""
    if len(events) < 2:
        return BotSignal("content_repetition", 0.0, 0.2, "Insufficient events")

    texts = [str(e.get("content") or e.get("title") or "")[:500] for e in events]
    texts = [t for t in texts if len(t) > 20]
    if len(texts) < 2:
        return BotSignal("content_repetition", 0.0, 0.2, "Insufficient text content")

    # Count near-duplicate pairs using simple shingling
    def _shingles(text: str, k: int = 4) -> frozenset:
        text = text.lower()
        return frozenset(text[i:i+k] for i in range(len(text) - k + 1))

    duplicate_pairs = 0
    total_pairs = 0
    shingles_list = [_shingles(t) for t in texts]

    for i in range(len(shingles_list)):
        for j in range(i + 1, min(i + 10, len(shingles_list))):  # limit comparisons
            a, b = shingles_list[i], shingles_list[j]
            if not a or not b:
                continue
            jaccard = len(a & b) / len(a | b)
            total_pairs += 1
            if jaccard >= _REPETITION_THRESHOLD:
                duplicate_pairs += 1

    if total_pairs == 0:
        return BotSignal("content_repetition", 0.0, 0.3, "Could not compare content")

    dup_rate = duplicate_pairs / total_pairs
    confidence = min(1.0, len(texts) / 10)

    desc = f"{dup_rate:.0%} of post pairs are near-duplicates"
    return BotSignal("content_repetition", round(dup_rate, 3), round(confidence, 3), desc)


def _regularity_signal(events: List[Dict[str, Any]]) -> BotSignal:
    """Temporal regularity — cron-pattern posting at unnaturally regular intervals."""
    if len(events) < 5:
        return BotSignal("temporal_regularity", 0.0, 0.2, "Need ≥5 events for regularity check")

    timestamps = sorted(t for t in (_parse_ts(e.get("created_at")) for e in events) if t)
    if len(timestamps) < 5:
        return BotSignal("temporal_regularity", 0.0, 0.2, "Insufficient timestamped events")

    # Compute intervals between consecutive posts (in seconds)
    intervals = [
        (timestamps[i+1] - timestamps[i]).total_seconds()
        for i in range(len(timestamps) - 1)
        if (timestamps[i+1] - timestamps[i]).total_seconds() > 0
    ]
    if not intervals:
        return BotSignal("temporal_regularity", 0.0, 0.3, "Zero-second intervals")

    mean_interval = sum(intervals) / len(intervals)
    if mean_interval == 0:
        return BotSignal("temporal_regularity", 0.5, 0.3, "Zero mean interval")

    # Coefficient of variation: low CV = very regular = bot-like
    variance = sum((x - mean_interval) ** 2 for x in intervals) / len(intervals)
    std_dev = math.sqrt(variance)
    cv = std_dev / mean_interval   # low = regular = suspicious

    # Score: low CV → high bot score
    # Human posting: CV typically > 1.5 (variable)
    # Bot posting: CV often < 0.5 (very regular)
    if cv < 0.3:
        score = 0.9
    elif cv < 0.6:
        score = 0.7
    elif cv < 1.0:
        score = 0.4
    else:
        score = 0.1

    confidence = min(1.0, len(intervals) / 15)
    desc = f"CV={cv:.2f} (low = very regular posting pattern)"
    return BotSignal("temporal_regularity", round(score, 3), round(confidence, 3), desc)


def _follower_ratio_signal(events: List[Dict[str, Any]]) -> Optional[BotSignal]:
    """Follower/following ratio from event metadata — if available."""
    # Look for follower data in any event's metadata
    for ev in events:
        meta = ev.get("metadata") or {}
        if isinstance(meta, str):
            try:
                import json
                meta = json.loads(meta)
            except Exception:
                meta = {}

        followers = meta.get("follower_count") or meta.get("followers_count")
        following = meta.get("following_count") or meta.get("friends_count")

        if followers is not None and following is not None:
            try:
                followers = int(followers)
                following = int(following)
            except (ValueError, TypeError):
                continue

            if followers == 0 and following > 500:
                # 0 followers, many following = likely new bot account
                return BotSignal(
                    "follower_ratio", 0.9, 0.9,
                    f"0 followers, {following} following — bot pattern",
                )

            if following > 0:
                ratio = followers / following
                if ratio < 0.1 and following > 100:
                    score = 0.8
                    desc = f"Follower ratio {ratio:.2f} ({followers}/{following}) — bot-like"
                elif ratio > 100 and followers > 10000:
                    score = 0.1
                    desc = f"High follower ratio {ratio:.1f} — looks organic"
                else:
                    score = max(0.0, 0.5 - ratio * 0.2)
                    desc = f"Follower ratio {ratio:.2f}"
                return BotSignal("follower_ratio", round(score, 3), 0.85, desc)

    return None   # No follower data available — skip this signal
