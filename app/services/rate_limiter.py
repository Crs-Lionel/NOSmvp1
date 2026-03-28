"""Per-source token-bucket rate limiter.

Each source gets its own bucket sized according to the known API limits.
Collectors call ``get_bucket(source).wait_and_consume()`` before every
outbound request so the pipeline self-throttles without any sleep()
hard-coding.
"""

import threading
import time
from typing import Dict, Tuple

# (tokens_per_second, burst_capacity)
_SOURCE_LIMITS: Dict[str, Tuple[float, float]] = {
    "reddit":      (0.50, 5),    # ~30 req/min, burst 5
    "hackernews":  (2.00, 10),
    "rss":         (2.00, 10),
    "google_news": (0.50, 3),
    "gdelt":       (1.00, 5),
    "trends":      (0.30, 2),
    "wikidata":    (1.00, 5),
    "wikipedia":   (1.00, 5),
    "finance_news":(1.00, 5),
    "mediastack":  (0.50, 3),
    "news":        (0.30, 2),
    "twitter":     (0.15, 2),    # v2 basic: ~9 req/min
    "fourchan":    (1.00, 10),   # no documented limit — be polite
    "pastebin":    (0.50, 5),
    "wayback":     (0.50, 5),    # CDX API — respect the Internet Archive
    "default":     (1.00, 5),
}

_buckets: Dict[str, "TokenBucket"] = {}
_buckets_lock = threading.Lock()


class TokenBucket:
    """Thread-safe token-bucket rate limiter."""

    def __init__(self, rate: float, capacity: float) -> None:
        self._rate = rate
        self._capacity = capacity
        self._tokens = capacity
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def consume(self, tokens: float = 1.0) -> bool:
        """Non-blocking consume. Returns False if not enough tokens."""
        with self._lock:
            self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False

    def wait_and_consume(self, tokens: float = 1.0) -> None:
        """Block until tokens are available, then consume."""
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return
                wait = (tokens - self._tokens) / self._rate
            time.sleep(min(wait, 5.0))

    # ------------------------------------------------------------------
    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
        self._last_refill = now


def get_bucket(source: str) -> TokenBucket:
    """Return (creating if needed) the TokenBucket for *source*."""
    with _buckets_lock:
        if source not in _buckets:
            rate, cap = _SOURCE_LIMITS.get(source, _SOURCE_LIMITS["default"])
            _buckets[source] = TokenBucket(rate=rate, capacity=cap)
        return _buckets[source]


def all_bucket_stats() -> Dict[str, float]:
    """Return remaining token count per source (for monitoring)."""
    with _buckets_lock:
        return {name: round(b._tokens, 2) for name, b in _buckets.items()}
