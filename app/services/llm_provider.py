"""LLM provider abstraction layer.

Supports multiple backends without requiring code changes at call sites.
Backend is selected via LLM_PROVIDER env var (default: openrouter).

Supported backends:
  openrouter  — cloud LLM via OpenRouter API (default)
  ollama      — local LLM via Ollama REST API (air-gap / on-prem)
  stub        — deterministic stub for testing / air-gap dry runs

All backends share the same interface: complete(prompt, model) -> (content, usage_dict).
Token usage dict always contains: prompt_tokens, completion_tokens, total_tokens, model.

Usage:
    from app.services.llm_provider import get_provider, LLMUnavailableError
    provider = get_provider()
    content, usage = provider.complete(prompt, model="...")
"""
from __future__ import annotations

import abc
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger

logger = get_logger("llm_provider")

_usage_lock = threading.Lock()
_usage_counter: dict[str, dict[str, dict[str, int]]] = defaultdict(
    lambda: defaultdict(
        lambda: {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )
)


class LLMUnavailableError(RuntimeError):
    pass


def _record_usage(model: str, raw: dict[str, Any] | None) -> dict[str, Any]:
    usage = {
        "prompt_tokens": int((raw or {}).get("prompt_tokens", 0) or 0),
        "completion_tokens": int((raw or {}).get("completion_tokens", 0) or 0),
        "total_tokens": int((raw or {}).get("total_tokens", 0) or 0),
        "model": model,
    }
    day = datetime.now(timezone.utc).date().isoformat()
    with _usage_lock:
        bucket = _usage_counter[day][model]
        bucket["prompt_tokens"] += usage["prompt_tokens"]
        bucket["completion_tokens"] += usage["completion_tokens"]
        bucket["total_tokens"] += usage["total_tokens"]
    return usage


def get_usage_summary() -> dict[str, dict[str, dict[str, int]]]:
    with _usage_lock:
        return {
            day: {model: dict(counts) for model, counts in models.items()}
            for day, models in _usage_counter.items()
        }


# ── Abstract base ─────────────────────────────────────────────────────────────

class LLMProvider(abc.ABC):
    """Abstract LLM provider.  All backends must implement complete()."""

    @abc.abstractmethod
    def complete(self, prompt: str, *, model: str) -> tuple[str, dict[str, Any]]:
        """Send prompt; return (content_str, usage_dict).

        Raises LLMUnavailableError on any failure.
        """


# ── OpenRouter backend ────────────────────────────────────────────────────────

class OpenRouterProvider(LLMProvider):
    """Cloud LLM via OpenRouter (default backend)."""

    _API_URL = "https://openrouter.ai/api/v1/chat/completions"

    def complete(self, prompt: str, *, model: str) -> tuple[str, dict[str, Any]]:
        from app.config.settings import get_settings
        from app.services.circuit_breaker import get_breaker
        from app.services.http_client import post

        settings = get_settings()
        if not settings.openrouter_api_key:
            raise LLMUnavailableError("OPENROUTER_API_KEY is not configured")

        breaker = get_breaker(
            "openrouter_llm",
            failure_threshold=settings.llm_circuit_breaker_failures,
            recovery_timeout=float(settings.llm_circuit_breaker_cooldown_seconds),
        )
        if breaker.is_open():
            raise LLMUnavailableError("LLM circuit breaker is open for OpenRouter")

        try:
            response = post(
                self._API_URL,
                headers={
                    "Authorization": f"Bearer {settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                },
                attempts=1,
            )
            response.raise_for_status()
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise ValueError("LLM response missing choices")
            breaker.record_success()
            usage = _record_usage(model, data.get("usage"))
            return choices[0]["message"]["content"], usage
        except LLMUnavailableError:
            raise
        except Exception as exc:
            breaker.record_failure()
            raise LLMUnavailableError(f"OpenRouter request failed: {exc}") from exc


# ── Ollama backend ────────────────────────────────────────────────────────────

class OllamaProvider(LLMProvider):
    """Local LLM via Ollama REST API.

    Required env vars:
        OLLAMA_ENDPOINT  — base URL, e.g. http://ollama:11434 (default)
        LLM_PROVIDER     — must be "ollama"

    Model name is passed through as-is; ensure the model is pulled in Ollama.
    Air-gap safe — zero outbound calls when Ollama is running locally.
    """

    _DEFAULT_ENDPOINT = "http://ollama:11434"

    def __init__(self, endpoint: str | None = None):
        import os
        self._endpoint = (endpoint or os.environ.get("OLLAMA_ENDPOINT") or self._DEFAULT_ENDPOINT).rstrip("/")

    def complete(self, prompt: str, *, model: str) -> tuple[str, dict[str, Any]]:
        from app.services.http_client import post

        url = f"{self._endpoint}/api/generate"
        try:
            response = post(
                url,
                json={"model": model, "prompt": prompt, "stream": False},
                attempts=1,
            )
            response.raise_for_status()
            data = response.json()
            content = data.get("response") or ""
            if not content:
                raise ValueError("Ollama response missing 'response' field")
            # Ollama reports eval_count/prompt_eval_count, not OpenAI tokens
            raw_usage = {
                "prompt_tokens": data.get("prompt_eval_count", 0),
                "completion_tokens": data.get("eval_count", 0),
                "total_tokens": data.get("prompt_eval_count", 0) + data.get("eval_count", 0),
            }
            usage = _record_usage(model, raw_usage)
            return content, usage
        except LLMUnavailableError:
            raise
        except Exception as exc:
            raise LLMUnavailableError(f"Ollama request failed: {exc}") from exc


# ── Stub backend (testing / dry-run) ─────────────────────────────────────────

class StubProvider(LLMProvider):
    """Deterministic stub — returns a fixed JSON-shaped response.

    Safe for CI, air-gap dry runs, and integration tests that don't need
    real LLM output.  Set LLM_PROVIDER=stub in the environment.
    """

    _RESPONSE = (
        '{"narrative_type": "neutral", "risk_score": "low", '
        '"sentiment": "neutral", "summary": "[stub response]", '
        '"confidence": 0.5}'
    )

    def complete(self, prompt: str, *, model: str) -> tuple[str, dict[str, Any]]:
        logger.debug("StubProvider returning canned response (model=%s)", model)
        usage = _record_usage(model, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})
        return self._RESPONSE, usage


# ── Factory ───────────────────────────────────────────────────────────────────

_provider_instance: LLMProvider | None = None
_provider_lock = threading.Lock()


def get_provider() -> LLMProvider:
    """Return the singleton LLM provider for the current configuration.

    Backend selected by LLM_PROVIDER env var:
        openrouter  (default)
        ollama
        stub
    """
    global _provider_instance
    if _provider_instance is not None:
        return _provider_instance

    with _provider_lock:
        if _provider_instance is not None:
            return _provider_instance

        import os
        backend = os.environ.get("LLM_PROVIDER", "openrouter").strip().lower()

        if backend == "ollama":
            logger.info("LLM backend: Ollama (local)")
            _provider_instance = OllamaProvider()
        elif backend == "stub":
            logger.warning("LLM backend: Stub (no real inference)")
            _provider_instance = StubProvider()
        else:
            if backend != "openrouter":
                logger.warning("Unknown LLM_PROVIDER=%r — falling back to openrouter", backend)
            logger.info("LLM backend: OpenRouter")
            _provider_instance = OpenRouterProvider()

        return _provider_instance


def reset_provider() -> None:
    """Force re-initialisation of the provider singleton (test helper)."""
    global _provider_instance
    with _provider_lock:
        _provider_instance = None
