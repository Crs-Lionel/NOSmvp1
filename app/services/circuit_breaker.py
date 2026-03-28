"""Per-source circuit breaker.

State machine: CLOSED → OPEN → HALF_OPEN → CLOSED

- CLOSED  : healthy, all requests flow through
- OPEN    : too many failures, requests blocked for ``recovery_timeout`` s
- HALF_OPEN: probing — one request allowed; success → CLOSED, failure → OPEN

Usage in collectors::

    from app.services.circuit_breaker import get_breaker, CircuitBreakerOpen

    breaker = get_breaker("fourchan")
    if breaker.is_open():
        logger.warning("Circuit open for fourchan — skipping")
        return
    try:
        result = do_request()
        breaker.record_success()
    except Exception as exc:
        breaker.record_failure()
        raise
"""

import threading
import time
from enum import Enum
from typing import Dict

from app.services.logger import get_logger

logger = get_logger("circuit_breaker")


class _State(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreakerOpen(Exception):
    """Raised when a circuit is open and a call is attempted."""


class CircuitBreaker:
    def __init__(
        self,
        source: str,
        failure_threshold: int = 5,
        recovery_timeout: float = 120.0,
        success_threshold: int = 2,
    ) -> None:
        self._source = source
        self._failure_threshold = failure_threshold
        self._recovery_timeout = recovery_timeout
        self._success_threshold = success_threshold

        self._state = _State.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._opened_at: float = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state.value

    def is_open(self) -> bool:
        """Return True if requests should be blocked right now."""
        with self._lock:
            if self._state == _State.OPEN:
                if time.monotonic() - self._opened_at >= self._recovery_timeout:
                    self._state = _State.HALF_OPEN
                    self._success_count = 0
                    logger.info("CircuitBreaker[%s] → HALF_OPEN (probing)", self._source)
                    return False
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            if self._state == _State.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self._success_threshold:
                    self._state = _State.CLOSED
                    self._failure_count = 0
                    self._success_count = 0
                    logger.info("CircuitBreaker[%s] → CLOSED (recovered)", self._source)
            elif self._state == _State.CLOSED:
                # Gradually forgive past failures on sustained success
                self._failure_count = max(0, self._failure_count - 1)

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            self._success_count = 0
            if self._state in (_State.CLOSED, _State.HALF_OPEN):
                if self._failure_count >= self._failure_threshold:
                    self._state = _State.OPEN
                    self._opened_at = time.monotonic()
                    logger.warning(
                        "CircuitBreaker[%s] → OPEN after %s failures (pausing %ss)",
                        self._source,
                        self._failure_count,
                        self._recovery_timeout,
                    )


# ------------------------------------------------------------------
_breakers: Dict[str, CircuitBreaker] = {}
_breakers_lock = threading.Lock()


def get_breaker(
    source: str,
    *,
    failure_threshold: int | None = None,
    recovery_timeout: float | None = None,
    success_threshold: int | None = None,
) -> CircuitBreaker:
    """Return (creating if needed) the CircuitBreaker for *source*."""
    with _breakers_lock:
        if source not in _breakers:
            kwargs = {}
            if failure_threshold is not None:
                kwargs["failure_threshold"] = failure_threshold
            if recovery_timeout is not None:
                kwargs["recovery_timeout"] = recovery_timeout
            if success_threshold is not None:
                kwargs["success_threshold"] = success_threshold
            _breakers[source] = CircuitBreaker(source=source, **kwargs)
        return _breakers[source]


def all_breaker_states() -> Dict[str, str]:
    """Return state string per source (for health endpoint)."""
    with _breakers_lock:
        return {name: cb.state for name, cb in _breakers.items()}
