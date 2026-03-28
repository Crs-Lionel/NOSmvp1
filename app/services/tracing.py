import contextlib
import contextvars
import time
import uuid
from typing import Optional


_trace_id_var = contextvars.ContextVar("trace_id", default="-")
_span_id_var = contextvars.ContextVar("span_id", default="-")
_correlation_id_var = contextvars.ContextVar("correlation_id", default="-")

# ── OpenTelemetry OTLP export (optional) ──────────────────────────────────────
# Initialised once at import time if OTEL_EXPORTER_OTLP_ENDPOINT is configured.
# Falls back gracefully when the packages are absent or the endpoint is unset.

_otel_tracer = None


def _init_otel() -> None:
    """Attempt to configure an OTLP trace exporter.

    Silently skips if the opentelemetry packages are not installed or the
    endpoint env var is not set.
    """
    global _otel_tracer
    try:
        from app.config.settings import get_settings
        settings = get_settings()
        endpoint = settings.otel_exporter_otlp_endpoint
        service_name = settings.otel_service_name
        if not endpoint:
            return

        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        exporter = OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _otel_tracer = trace.get_tracer(service_name)
    except Exception:
        # opentelemetry packages absent or misconfigured — degrade silently.
        _otel_tracer = None


_init_otel()


def _new_id() -> str:
    return uuid.uuid4().hex


def get_trace_context() -> dict[str, str]:
    return {
        "trace_id": _trace_id_var.get(),
        "span_id": _span_id_var.get(),
        "correlation_id": _correlation_id_var.get(),
    }


def ensure_trace_context(correlation_id: str | None = None) -> dict[str, str]:
    if _trace_id_var.get() == "-":
        _trace_id_var.set(_new_id())
    if _span_id_var.get() == "-":
        _span_id_var.set(_new_id()[:16])
    if correlation_id:
        _correlation_id_var.set(correlation_id)
    elif _correlation_id_var.get() == "-":
        _correlation_id_var.set(_trace_id_var.get())
    return get_trace_context()


@contextlib.contextmanager
def start_trace(correlation_id: Optional[str] = None, operation_name: str = "request"):
    trace_id = _new_id()
    span_id = _new_id()[:16]
    correlation = correlation_id or trace_id
    trace_token = _trace_id_var.set(trace_id)
    span_token = _span_id_var.set(span_id)
    correlation_token = _correlation_id_var.set(correlation)
    started_at = time.perf_counter()

    # Emit to OTLP if configured
    otel_span_ctx = None
    if _otel_tracer is not None:
        try:
            otel_span_ctx = _otel_tracer.start_as_current_span(operation_name)
            otel_span = otel_span_ctx.__enter__()
            otel_span.set_attribute("trace_id", trace_id)
            otel_span.set_attribute("correlation_id", correlation)
        except Exception:
            otel_span_ctx = None

    try:
        yield {
            "trace_id": trace_id,
            "span_id": span_id,
            "correlation_id": correlation,
            "started_at": started_at,
        }
    finally:
        if otel_span_ctx is not None:
            try:
                otel_span_ctx.__exit__(None, None, None)
            except Exception:
                pass
        _trace_id_var.reset(trace_token)
        _span_id_var.reset(span_token)
        _correlation_id_var.reset(correlation_token)


@contextlib.contextmanager
def trace_span(name: str):
    ensure_trace_context()
    parent_span = _span_id_var.get()
    span_token = _span_id_var.set(_new_id()[:16])
    started_at = time.perf_counter()

    otel_span_ctx = None
    if _otel_tracer is not None:
        try:
            otel_span_ctx = _otel_tracer.start_as_current_span(name)
            otel_span_ctx.__enter__()
        except Exception:
            otel_span_ctx = None

    try:
        yield {
            "name": name,
            "trace_id": _trace_id_var.get(),
            "span_id": _span_id_var.get(),
            "parent_span_id": parent_span,
            "started_at": started_at,
        }
    finally:
        if otel_span_ctx is not None:
            try:
                otel_span_ctx.__exit__(None, None, None)
            except Exception:
                pass
        _span_id_var.reset(span_token)


def get_trace_headers() -> dict[str, str]:
    context = ensure_trace_context()
    return {
        "X-Trace-Id": context["trace_id"],
        "X-Span-Id": context["span_id"],
        "X-Correlation-Id": context["correlation_id"],
    }
