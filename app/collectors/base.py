"""Multi-tier collector infrastructure.

Every API-dependent collector can be wrapped in a MultiTierCollector that
tries strategies in order (T1 → T2 → T3 → T4) and falls back automatically
when a tier is unavailable or its circuit breaker is open.

Usage — defining a chain::

    from app.collectors.base import MultiTierCollector, CollectorStrategy

    class TwitterAPIStrategy(CollectorStrategy):
        tier      = 1
        platform  = "twitter"
        source_id = "twitter_api_v2"

        def is_available(self) -> bool:
            return bool(get_settings().twitter_bearer_token)

        def collect(self) -> list[dict]:
            ...return list of normalise_event dicts...

    TWITTER_CHAIN = MultiTierCollector("twitter", [
        TwitterAPIStrategy(),
        SnscrapeTwitterStrategy(),
        NitterStrategy(),
        GdeltTwitterStrategy(),
    ])

    # In the pipeline / ingestion script:
    def fetch_twitter():
        return TWITTER_CHAIN.collect()

Each returned event gets two extra keys injected automatically:
    collection_tier   : int   (1–4)
    collection_source : str   (strategy.source_id)

These flow into source_reliability scoring — lower tiers get a baseline
reliability weight discount in NTI computation.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Optional

from app.services.circuit_breaker import get_breaker
from app.services.logger import get_logger

logger = get_logger("collector_base")

# How many consecutive errors before we mark a strategy's circuit OPEN.
# Strategies use a dedicated breaker keyed by source_id, so they don't
# interfere with each other or the platform-level breaker.
_FAILURE_THRESHOLD = 3
_RECOVERY_TIMEOUT  = 600.0   # 10 minutes before retrying a failed tier


class CollectorStrategy(ABC):
    """Abstract base for a single-tier collection strategy."""

    # Subclasses MUST set these at class level.
    tier:      int  = 0     # 1 = official API, 2 = lib/unofficial, 3 = public, 4 = archive
    platform:  str  = ""    # e.g. "twitter", "youtube"
    source_id: str  = ""    # unique key for circuit breaker, e.g. "twitter_api_v2"

    # Reliability baseline injected into each event (overridable per strategy).
    # NTI scoring multiplies this against the event's computed weight.
    reliability_baseline: float = 1.0

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this strategy has the required credentials / deps."""

    @abstractmethod
    def collect(self) -> list[dict]:
        """Run collection and return a list of normalize_event dicts.

        Raise any exception on hard failure — MultiTierCollector will catch it,
        record a circuit-breaker failure, and move to the next tier.
        """

    # ------------------------------------------------------------------
    # Internal helpers — not meant to be overridden

    @property
    def _breaker(self):
        return get_breaker(self.source_id or f"{self.platform}_t{self.tier}")

    def _tag(self, events: list[dict]) -> list[dict]:
        """Inject tier / source metadata into every event dict."""
        for ev in events:
            ev["collection_tier"]   = self.tier
            ev["collection_source"] = self.source_id
            # Inject baseline into metadata so source_reliability can read it.
            ev.setdefault("metadata", {})["reliability_baseline"] = self.reliability_baseline
        return events


# Default reliability baselines per tier
_TIER_RELIABILITY: dict[int, float] = {
    1: 1.00,   # official API — ground truth
    2: 0.85,   # library / unofficial auth
    3: 0.70,   # public endpoints / RSS / scraping
    4: 0.55,   # aggregated archives
}


class MultiTierCollector:
    """Orchestrates a chain of CollectorStrategy instances.

    Tries each strategy in tier order. A strategy is skipped when:
    - is_available() returns False (missing creds / deps)
    - its circuit breaker is OPEN (too many recent failures)

    On success from any tier, the remaining tiers are not called.
    If ALL tiers fail or are unavailable, returns an empty list and logs a warning.

    Parameters
    ----------
    platform:
        Human label used in log messages (e.g. "twitter").
    strategies:
        Ordered list of CollectorStrategy instances, lowest tier first.
    min_tier:
        If set, strategies with tier < min_tier are skipped entirely.
        Useful to force scraping for testing (``min_tier=2``).
    merge_tiers:
        If True, ALL available tiers are collected and results merged
        (deduplication happens via event fingerprints).
        Default False — stops at first successful tier.
    """

    def __init__(
        self,
        platform: str,
        strategies: list[CollectorStrategy],
        min_tier: int = 1,
        merge_tiers: bool = False,
    ) -> None:
        self.platform     = platform
        self.strategies   = sorted(strategies, key=lambda s: s.tier)
        self.min_tier     = min_tier
        self.merge_tiers  = merge_tiers

    def collect(self) -> list[dict]:
        """Run the strategy chain and return collected events."""
        all_events:  list[dict] = []
        seen_fps:    set[str]   = set()
        any_success: bool       = False

        for strategy in self.strategies:
            if strategy.tier < self.min_tier:
                continue

            # Apply default reliability baseline from tier if not overridden.
            if strategy.reliability_baseline == 1.0 and strategy.tier in _TIER_RELIABILITY:
                strategy.reliability_baseline = _TIER_RELIABILITY[strategy.tier]

            try:
                available = strategy.is_available()
            except Exception as exc:
                logger.warning(
                    "[%s] T%s (%s) availability check failed: %s — skipping",
                    self.platform, strategy.tier, strategy.source_id, exc,
                )
                continue

            if not available:
                logger.debug(
                    "[%s] T%s (%s) unavailable — skipping",
                    self.platform, strategy.tier, strategy.source_id,
                )
                continue

            breaker = strategy._breaker
            if breaker.is_open():
                logger.warning(
                    "[%s] T%s (%s) circuit OPEN — skipping",
                    self.platform, strategy.tier, strategy.source_id,
                )
                continue

            try:
                t0     = time.monotonic()
                events = strategy.collect()
                elapsed = time.monotonic() - t0

                tagged = strategy._tag(events)

                if self.merge_tiers:
                    # Deduplicate by fingerprint across tiers.
                    for ev in tagged:
                        fp = ev.get("fingerprint") or ev.get("event_id", "")
                        if fp not in seen_fps:
                            seen_fps.add(fp)
                            all_events.append(ev)
                else:
                    all_events = tagged

                breaker.record_success()
                any_success = True
                logger.info(
                    "[%s] T%s (%s) collected %d events in %.1fs",
                    self.platform, strategy.tier, strategy.source_id,
                    len(tagged), elapsed,
                )

                if not self.merge_tiers:
                    # Stop at first successful tier.
                    break

            except Exception as exc:
                breaker.record_failure()
                logger.warning(
                    "[%s] T%s (%s) failed: %s — trying next tier",
                    self.platform, strategy.tier, strategy.source_id, exc,
                )
                continue

        if not any_success:
            logger.warning(
                "[%s] ALL tiers failed or unavailable — returning empty",
                self.platform,
            )

        return all_events

    def status(self) -> list[dict]:
        """Return health status of each strategy in the chain."""
        rows = []
        for s in self.strategies:
            try:
                available = s.is_available()
            except Exception as exc:
                available = False
                logger.warning(
                    "[%s] T%s (%s) availability check failed during status: %s",
                    self.platform, s.tier, s.source_id, exc,
                )
            breaker = s._breaker
            rows.append({
                "platform":    self.platform,
                "tier":        s.tier,
                "source_id":   s.source_id,
                "available":   available,
                "circuit":     breaker.state,
                "reliability": s.reliability_baseline,
            })
        return rows
