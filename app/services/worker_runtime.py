import time

from app.config.settings import get_settings
from app.services.queue_provider import get_queue_provider
from app.storage.worker_state_repository import record_worker_heartbeat


class WorkerHeartbeat:
    def __init__(self, worker_name: str, worker_kind: str = "thread", interval_seconds: float = 5.0):
        self.worker_name = worker_name
        self.worker_kind = worker_kind
        self.interval_seconds = interval_seconds
        self._last_sent = 0.0

    def beat(self, status: str = "healthy", metadata: dict | None = None):
        now = time.monotonic()
        if now - self._last_sent < self.interval_seconds and status == "healthy":
            return
        settings = get_settings()
        queue_provider = get_queue_provider()
        claim = queue_provider.refresh_worker_claim(self.worker_name, ttl_seconds=30)
        merged_metadata = dict(metadata or {})
        merged_metadata["claim"] = claim
        record_worker_heartbeat(
            worker_name=self.worker_name,
            worker_kind=self.worker_kind,
            queue_backend=settings.queue_backend,
            status=status if claim.get("claimed", True) else "degraded",
            metadata=merged_metadata,
        )
        self._last_sent = now
