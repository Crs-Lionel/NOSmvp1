import logging
from pathlib import Path

from app.config.settings import get_settings
from app.services.tracing import get_trace_context


class TraceContextFilter(logging.Filter):
    def filter(self, record):
        context = get_trace_context()
        record.trace_id = context["trace_id"]
        record.span_id = context["span_id"]
        record.correlation_id = context["correlation_id"]
        return True


def get_logger(name: str):
    settings = get_settings()
    log_dir = Path(settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, settings.log_level, logging.INFO))

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | trace=%(trace_id)s | span=%(span_id)s | corr=%(correlation_id)s | %(message)s"
    )
    trace_filter = TraceContextFilter()

    # console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(trace_filter)

    # file handler
    file_handler = logging.FileHandler(log_dir / "system.log")
    file_handler.setFormatter(formatter)
    file_handler.addFilter(trace_filter)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    logger.propagate = False

    return logger
