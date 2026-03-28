"""Control Plane Client — self-registration and heartbeat for NOS nodes.

Every NOS node (including the hub itself) runs this client on startup.
It:
  1. Registers the node with the local deployment registry (self) on boot.
  2. If HUB_URL is configured, registers with the upstream hub and sends
     periodic heartbeats.
  3. Reports telemetry (CPU, memory, queue depth, worker count) on each beat.

Hub-and-spoke topology (CA Architecture Decision 2.5.1):
  - Authority hub  → no HUB_URL; accepts registrations from peers
  - Regional hubs  → HUB_URL points to authority; relay telemetry upward
  - Leaf nodes     → HUB_URL points to nearest regional hub
  - Air-gap nodes  → HUB_URL absent; heartbeat is local-only

The heartbeat thread is a daemon thread — it will not block process shutdown.
Call start_heartbeat() once on application startup.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from app.services.logger import get_logger
from app.storage.deployment_registry import (
    STATUS_ACTIVE,
    STATUS_DEGRADED,
    STATUS_OFFLINE,
    record_telemetry,
    register_node,
)

logger = get_logger("control_plane_client")

# ── Configuration (read from environment) ─────────────────────────────────────

def _env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, default)


def _heartbeat_interval() -> int:
    try:
        return int(_env("NOS_HEARTBEAT_INTERVAL", "60") or 60)
    except ValueError:
        return 60


NOS_VERSION = _env("NOS_VERSION", "0.1.0") or "0.1.0"
APP_ENV     = _env("APP_ENV", "cloud") or "cloud"
HUB_URL     = _env("HOS_HUB_URL") or _env("HUB_URL")  # absent → local-only
NODE_NAME   = _env("NOS_NODE_NAME") or _env("HOSTNAME") or "unnamed-node"

# ── Singleton heartbeat thread ─────────────────────────────────────────────────

_heartbeat_thread: threading.Thread | None = None
_stop_event = threading.Event()


# ── Telemetry collection ───────────────────────────────────────────────────────

def _collect_telemetry() -> dict[str, Any]:
    """Collect current node telemetry. Never raises."""
    telemetry: dict[str, Any] = {}

    # ── System metrics ────────────────────────────────────────────────────────
    try:
        import psutil  # type: ignore
        telemetry["cpu_pct"] = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        telemetry["mem_mb"] = round(mem.used / 1024 / 1024, 1)
        p = psutil.Process()
        telemetry["uptime_seconds"] = int(time.time() - p.create_time())
    except Exception:
        pass

    # ── Service availability ──────────────────────────────────────────────────
    try:
        from app.storage.database import get_connection
        get_connection().execute("SELECT 1")
        telemetry["db_healthy"] = 1
    except Exception:
        telemetry["db_healthy"] = 0

    try:
        import urllib.request
        with urllib.request.urlopen("http://localhost:8000/api/v1/health", timeout=2) as r:
            telemetry["api_healthy"] = 1 if r.status < 300 else 0
    except Exception:
        telemetry["api_healthy"] = 0

    try:
        from app.services.worker_runtime import get_active_worker_count
        count = get_active_worker_count()
        telemetry["active_workers"]  = count
        telemetry["worker_healthy"]  = 1 if count > 0 else 0
    except Exception:
        telemetry["worker_healthy"] = 0

    # ── Pipeline health ───────────────────────────────────────────────────────
    try:
        from app.services.event_bus import get_queue_depth
        telemetry["queue_depth"]          = get_queue_depth()
        telemetry["pipeline_queue_depth"] = telemetry["queue_depth"]
    except Exception:
        pass

    try:
        from app.services.monitoring import get_pipeline_metrics
        metrics = get_pipeline_metrics()
        telemetry["pipeline_error_rate"]  = metrics.get("error_rate")
        telemetry["pipeline_latency_ms"]  = metrics.get("latency_ms")
    except Exception:
        pass

    # ── Policy enforcement metrics (last heartbeat window) ────────────────────
    try:
        from app.storage.policy_repository import get_policy_audit_log
        recent = get_policy_audit_log(limit=500)
        telemetry["policy_denials"]   = sum(1 for r in recent if r.get("decision") == "deny")
        telemetry["policy_overrides"] = sum(1 for r in recent if "override" in (r.get("reason") or ""))
        telemetry["policy_anomalies"] = sum(1 for r in recent if r.get("decision") == "error")
    except Exception:
        pass

    return telemetry


def _schema_version() -> int | None:
    try:
        from app.storage.migrations.registry import LATEST_SCHEMA_VERSION
        return LATEST_SCHEMA_VERSION
    except Exception:
        return None


# ── Hub communication ──────────────────────────────────────────────────────────

def _post_to_hub(path: str, payload: dict[str, Any]) -> bool:
    """POST JSON payload to hub with node identity signature. Returns True on success."""
    if not HUB_URL:
        return False
    try:
        import json as _json
        import urllib.request
        from app.services.node_identity import get_node_identity
        from app.services.node_auth import sign_request

        identity = get_node_identity()
        url  = HUB_URL.rstrip("/") + path
        data = _json.dumps(payload).encode()
        auth_headers = sign_request(identity.node_id, data, identity.private_key_pem)

        headers = {"Content-Type": "application/json", **auth_headers}
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status < 300
    except Exception as exc:
        logger.debug("Hub POST %s failed: %s", path, exc)
        return False


def _register_with_hub(node_id: str, cert_pem: str) -> bool:
    """Register this node with its upstream hub."""
    payload = {
        "node_id":        node_id,
        "node_name":      NODE_NAME,
        "environment":    APP_ENV,
        "nos_version":    NOS_VERSION,
        "schema_version": _schema_version(),
        "hub_url":        HUB_URL,
        "cert_pem":       cert_pem,
    }
    ok = _post_to_hub("/api/v1/control/register", payload)
    if ok:
        logger.info("Registered with hub: %s", HUB_URL)
    else:
        logger.warning("Hub registration failed — operating in degraded mode")
    return ok


def _send_heartbeat_to_hub(node_id: str, telemetry: dict[str, Any]) -> bool:
    """Send heartbeat telemetry to the upstream hub."""
    payload = {
        "node_id":     node_id,
        "nos_version": NOS_VERSION,
        **telemetry,
    }
    return _post_to_hub("/api/v1/control/heartbeat", payload)


# ── Self-registration ──────────────────────────────────────────────────────────

def self_register() -> str:
    """Register this node in the local deployment registry. Returns node_id."""
    from app.services.node_identity import get_node_identity
    identity = get_node_identity()

    register_node(
        node_id=identity.node_id,
        node_name=NODE_NAME,
        environment=identity.environment,
        nos_version=NOS_VERSION,
        schema_version=_schema_version(),
        hub_url=HUB_URL,
        cert_fingerprint=identity.node_id,  # fingerprint IS the node_id
    )
    logger.info(
        "Self-registered: node=%s env=%s version=%s",
        identity.node_id[:16], identity.environment, NOS_VERSION,
    )

    # Attempt hub registration (non-fatal)
    if HUB_URL:
        _register_with_hub(identity.node_id, identity.cert_pem)

    return identity.node_id


# ── Heartbeat loop ─────────────────────────────────────────────────────────────

def _heartbeat_loop(node_id: str, interval: int) -> None:
    """Background heartbeat — runs until _stop_event is set."""
    logger.info("Heartbeat loop started (interval=%ds)", interval)
    while not _stop_event.wait(timeout=interval):
        try:
            telemetry = _collect_telemetry()
            # Separate system-level fields accepted by record_telemetry from extended ones
            _base_keys = {"cpu_pct", "mem_mb", "uptime_seconds", "queue_depth",
                          "active_workers", "error_count"}
            base_telemetry = {k: v for k, v in telemetry.items() if k in _base_keys}
            record_telemetry(
                node_id,
                nos_version=NOS_VERSION,
                schema_version=_schema_version(),
                status=STATUS_ACTIVE,
                **base_telemetry,
                metadata={k: v for k, v in telemetry.items() if k not in _base_keys},
            )
            if HUB_URL:
                ok = _send_heartbeat_to_hub(node_id, telemetry)
                if not ok:
                    record_telemetry(node_id, status=STATUS_DEGRADED)
        except Exception as exc:
            logger.warning("Heartbeat error: %s", exc)

    # Final offline status on clean shutdown
    try:
        record_telemetry(node_id, status=STATUS_OFFLINE)
    except Exception:
        pass
    logger.info("Heartbeat loop stopped")


# ── Public API ─────────────────────────────────────────────────────────────────

def start_heartbeat() -> None:
    """Start the background heartbeat thread (idempotent — safe to call twice).

    Call once from application startup (e.g., FastAPI lifespan or main.py).
    """
    global _heartbeat_thread

    if _heartbeat_thread is not None and _heartbeat_thread.is_alive():
        return  # already running

    node_id = self_register()
    interval = _heartbeat_interval()
    _stop_event.clear()

    _heartbeat_thread = threading.Thread(
        target=_heartbeat_loop,
        args=(node_id, interval),
        daemon=True,
        name="nos-heartbeat",
    )
    _heartbeat_thread.start()
    logger.info("Heartbeat thread started (node=%s)", node_id[:16])


def stop_heartbeat() -> None:
    """Signal the heartbeat thread to stop. Blocks until it exits (max 5s)."""
    _stop_event.set()
    if _heartbeat_thread is not None:
        _heartbeat_thread.join(timeout=5)


def get_self_node_id() -> str | None:
    """Return the local node_id if already registered, else None."""
    try:
        from app.services.node_identity import get_node_identity
        return get_node_identity().node_id
    except Exception:
        return None
