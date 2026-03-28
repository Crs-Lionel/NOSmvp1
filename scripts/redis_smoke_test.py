#!/usr/bin/env python3
"""
Redis queue smoke test for Narrative OS.

Validates that the Redis queue backend works correctly end-to-end:
  1. Connects to Redis using QUEUE_REDIS_URL
  2. Publishes test events to raw/clean/filter queues
  3. Consumes and verifies the payloads round-trip correctly
  4. Validates worker lease claim/refresh/release cycle
  5. Reports queue depth before and after

Usage:
    QUEUE_REDIS_URL=redis://localhost:6379/0 python scripts/redis_smoke_test.py
    python scripts/redis_smoke_test.py --url redis://redis:6379/0
    python scripts/redis_smoke_test.py --url redis://localhost:6379/0 --verbose
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _check(condition: bool, message: str) -> None:
    if condition:
        print(f"  [PASS] {message}")
    else:
        print(f"  [FAIL] {message}")
        sys.exit(1)


def run_smoke_test(redis_url: str, verbose: bool = False) -> bool:
    """Run the full Redis smoke test suite.

    Returns True if all checks pass, exits with code 1 on first failure.
    """
    try:
        import redis as redis_lib
    except ImportError:
        print("ERROR: redis package not installed. Run: pip install redis")
        return False

    print(f"\nNarrative OS — Redis Smoke Test")
    print(f"Target: {redis_url}")
    print("=" * 50)

    # ── 1. Raw connection ─────────────────────────────────────────────────────
    print("\n[1] Connection")
    try:
        r = redis_lib.from_url(redis_url, decode_responses=True, socket_connect_timeout=5)
        pong = r.ping()
        _check(pong, f"PING → PONG")
        info = r.info("server")
        if verbose:
            print(f"       Redis version: {info.get('redis_version', 'unknown')}")
    except Exception as exc:
        print(f"  [FAIL] Cannot connect to Redis: {exc}")
        return False

    # ── 2. Queue provider ─────────────────────────────────────────────────────
    print("\n[2] Queue provider")
    os.environ["QUEUE_BACKEND"] = "redis"
    os.environ["QUEUE_REDIS_URL"] = redis_url

    from app.services.queue_provider import RedisQueueProvider
    provider = RedisQueueProvider(redis_url)

    # Clean state
    provider.clear()
    depth = provider.depth()
    _check(all(v == 0 for v in depth.values()), f"Queues empty after clear: {depth}")

    # ── 3. Publish / consume ──────────────────────────────────────────────────
    print("\n[3] Publish / consume round-trip")

    test_event = {
        "event_id": "smoke-test-001",
        "platform": "smoke_test",
        "content": "This is a smoke test event",
        "created_at": "2026-03-19T02:00:00Z",
    }

    for queue_name in ("raw", "clean", "filter"):
        provider.publish(queue_name, {**test_event, "queue": queue_name})

    depth = provider.depth()
    _check(depth["raw"] == 1, f"raw queue depth=1 (got {depth['raw']})")
    _check(depth["clean"] == 1, f"clean queue depth=1 (got {depth['clean']})")
    _check(depth["filter"] == 1, f"filter queue depth=1 (got {depth['filter']})")

    for queue_name in ("raw", "clean", "filter"):
        consumed = provider.consume(queue_name)
        _check(consumed is not None, f"Consumed from {queue_name}")
        _check(consumed.get("event_id") == "smoke-test-001", f"{queue_name}: event_id preserved")
        _check(consumed.get("queue") == queue_name, f"{queue_name}: queue tag preserved")

    depth = provider.depth()
    _check(all(v == 0 for v in depth.values()), f"Queues empty after consume: {depth}")

    # ── 4. JSON serialization (datetime, nested) ──────────────────────────────
    print("\n[4] JSON serialization")
    from datetime import datetime, timezone

    complex_event = {
        "event_id": "smoke-002",
        "created_at": datetime.now(timezone.utc),
        "metadata": {"tags": ["disinformation", "health"], "score": 0.87},
    }
    provider.publish("raw", complex_event)
    consumed = provider.consume("raw")
    _check(consumed is not None, "datetime event published and consumed")
    _check(isinstance(consumed["created_at"], str), f"datetime serialised as string: {consumed['created_at']}")
    _check(consumed["metadata"]["score"] == 0.87, "nested float preserved")

    # ── 5. Worker lease lifecycle ─────────────────────────────────────────────
    print("\n[5] Worker lease lifecycle")

    claim1 = provider.claim_worker("worker-1", ttl_seconds=10)
    _check(claim1["claimed"], "worker-1 claimed lease")

    claim2 = provider.claim_worker("worker-1", ttl_seconds=10)
    _check(not claim2["claimed"], "worker-1 cannot double-claim (NX semantics)")

    refresh = provider.refresh_worker_claim("worker-1", ttl_seconds=10)
    _check(refresh["claimed"], "worker-1 refreshed lease")

    release = provider.release_worker("worker-1")
    _check(release["released"], "worker-1 released lease")

    claim3 = provider.claim_worker("worker-1", ttl_seconds=10)
    _check(claim3["claimed"], "worker-1 can re-claim after release")
    provider.release_worker("worker-1")

    # ── 6. Lease enumeration ──────────────────────────────────────────────────
    print("\n[6] Lease enumeration")

    provider.claim_worker("worker-a", ttl_seconds=30)
    provider.claim_worker("worker-b", ttl_seconds=30)
    leases = provider.lease_state()
    _check("worker-a" in leases, f"worker-a in lease_state: {list(leases)}")
    _check("worker-b" in leases, f"worker-b in lease_state: {list(leases)}")
    provider.release_worker("worker-a")
    provider.release_worker("worker-b")

    # ── 7. Throughput micro-benchmark ─────────────────────────────────────────
    print("\n[7] Throughput")
    n = 500
    t0 = time.perf_counter()
    for i in range(n):
        provider.publish("raw", {"i": i, "data": "x" * 100})
    pub_ms = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    consumed_count = 0
    while provider.consume("raw") is not None:
        consumed_count += 1
    con_ms = (time.perf_counter() - t1) * 1000

    _check(consumed_count == n, f"Consumed {consumed_count}/{n} events")
    _check(pub_ms < 5000, f"Published {n} events in {pub_ms:.0f}ms (< 5s)")
    _check(con_ms < 5000, f"Consumed {n} events in {con_ms:.0f}ms (< 5s)")
    if verbose:
        print(f"       Publish: {n / (pub_ms / 1000):.0f} events/sec")
        print(f"       Consume: {n / (con_ms / 1000):.0f} events/sec")

    # ── Final cleanup ─────────────────────────────────────────────────────────
    provider.clear()
    print("\n" + "=" * 50)
    print("All checks PASSED ✓")
    print(f"Redis queue backend is production-ready at: {redis_url}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Redis queue smoke test")
    parser.add_argument("--url", default=os.environ.get("QUEUE_REDIS_URL", "redis://localhost:6379/0"))
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    ok = run_smoke_test(args.url, verbose=args.verbose)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
