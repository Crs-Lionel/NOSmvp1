import random
import time
from typing import Optional

import requests

from app.config.settings import get_settings
from app.services.logger import get_logger
from app.services.tracing import get_trace_headers, trace_span

logger = get_logger("http_client")


def _is_blocked_network_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return (
        "winerror 10013" in message
        or "forbidden by its access permissions" in message
        or "getaddrinfo failed" in message
    )


def _jitter_backoff(attempt: int, base: float = 1.0, cap: float = 60.0) -> float:
    """Full-jitter exponential backoff — prevents thundering herd on retries."""
    return random.uniform(0, min(cap, base * (2 ** attempt)))


def _request(method: str, url: str, source: Optional[str] = None, **kwargs):
    """
    Core HTTP request with retry, rate limiting, and circuit breaking.

    Args:
        method:  HTTP verb.
        url:     Target URL.
        source:  Logical source name (e.g. "reddit", "fourchan").
                 When provided, a per-source TokenBucket is consumed before
                 each attempt and the CircuitBreaker state is updated on
                 success/failure.  Existing callers that omit *source*
                 continue to work exactly as before.
    """
    settings = get_settings()
    timeout = kwargs.pop("timeout", settings.request_timeout_seconds)
    attempts = kwargs.pop("attempts", settings.request_retry_attempts)
    backoff = kwargs.pop("backoff", settings.request_retry_backoff_seconds)

    # --- circuit breaker check (before spending any tokens) ----------
    if source:
        from app.services.circuit_breaker import get_breaker
        breaker = get_breaker(source)
        if breaker.is_open():
            logger.warning("CircuitBreaker[%s] OPEN — skipping request to %s", source, url)
            raise requests.RequestException(f"Circuit open for source '{source}'")
    else:
        breaker = None

    # --- token bucket (rate limiter) ---------------------------------
    if source:
        from app.services.rate_limiter import get_bucket
        get_bucket(source).wait_and_consume()

    last_error = None

    for attempt in range(1, attempts + 1):
        try:
            headers = dict(kwargs.pop("headers", {}) or {})
            headers.update(get_trace_headers())
            with trace_span(f"http.{method.lower()}"):
                response = requests.request(
                    method, url, timeout=timeout, headers=headers, **kwargs
                )

            # Respect API-level rate limit headers (429)
            if response.status_code == 429:
                retry_after = float(response.headers.get("Retry-After", backoff * attempt))
                logger.warning(
                    "Rate limited by %s (attempt %s/%s) — sleeping %.1fs",
                    url, attempt, attempts, retry_after,
                )
                time.sleep(retry_after)
                if breaker:
                    breaker.record_failure()
                continue

            if response.status_code >= 500 and attempt < attempts:
                logger.warning(
                    "Retrying %s %s after server error %s (attempt %s/%s)",
                    method.upper(), url, response.status_code, attempt, attempts,
                )
                time.sleep(_jitter_backoff(attempt, base=backoff))
                if breaker:
                    breaker.record_failure()
                continue

            if breaker:
                breaker.record_success()
            return response

        except requests.RequestException as exc:
            last_error = exc
            if breaker:
                breaker.record_failure()

            if _is_blocked_network_error(exc):
                logger.warning(
                    "Skipping retries for %s %s — outbound access blocked: %s",
                    method.upper(), url, exc,
                )
                break

            if attempt >= attempts:
                break

            logger.warning(
                "Retrying %s %s after error (attempt %s/%s): %s",
                method.upper(), url, attempt, attempts, exc,
            )
            time.sleep(_jitter_backoff(attempt, base=backoff))

    raise last_error


def get(url: str, source: Optional[str] = None, **kwargs):
    return _request("get", url, source=source, **kwargs)


def post(url: str, source: Optional[str] = None, **kwargs):
    return _request("post", url, source=source, **kwargs)
