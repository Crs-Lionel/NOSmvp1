"""
Load test script for Narrative OS API.

Tests the API under concurrent load to validate:
- p50 / p95 / p99 response times
- Error rate under sustained load
- Database connection pool behaviour

Usage:
    python scripts/load_test.py                          # default: 20 users, 60s, localhost:8000
    python scripts/load_test.py --users 50 --duration 120
    python scripts/load_test.py --host http://my.server:8000 --api-key mykey
    python scripts/load_test.py --report-only logs/load_test_report.json   # print existing report

Pass criterion: error_rate < 1% AND p95_ms < 2000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    import httpx
    _HAS_HTTPX = True
except ImportError:
    _HAS_HTTPX = False

try:
    import requests as _requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False


# ── Configuration ─────────────────────────────────────────────────────────────

DEFAULT_HOST = "http://localhost:8000"
DEFAULT_USERS = 20
DEFAULT_DURATION_S = 60
PASS_P95_MS = 2000
PASS_ERROR_RATE = 0.01   # 1%

ENDPOINTS = [
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/narratives?limit=10"),
    ("GET", "/api/v1/metrics/roi"),
    ("GET", "/api/v1/workers"),
    ("GET", "/api/v1/sources"),
]


# ── Result types ──────────────────────────────────────────────────────────────

@dataclass
class RequestResult:
    endpoint: str
    method: str
    status_code: int
    latency_ms: float
    error: str = ""


@dataclass
class LoadTestReport:
    started_at: str
    finished_at: str
    host: str
    concurrent_users: int
    duration_seconds: int
    total_requests: int
    successful_requests: int
    failed_requests: int
    error_rate_pct: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    avg_ms: float
    min_ms: float
    max_ms: float
    throughput_rps: float
    passed: bool
    failure_reason: str = ""
    per_endpoint: dict = field(default_factory=dict)


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def _make_request(host: str, method: str, path: str, api_key: str) -> RequestResult:
    url = host.rstrip("/") + path
    headers = {"X-API-Key": api_key} if api_key else {}
    t0 = time.perf_counter()
    try:
        if _HAS_HTTPX:
            with httpx.Client(timeout=10) as client:
                resp = client.request(method, url, headers=headers)
            status = resp.status_code
            error = "" if status < 500 else f"HTTP {status}"
        elif _HAS_REQUESTS:
            resp = _requests.request(method, url, headers=headers, timeout=10)
            status = resp.status_code
            error = "" if status < 500 else f"HTTP {status}"
        else:
            raise RuntimeError("Neither httpx nor requests is available. Install httpx: pip install httpx")
    except Exception as exc:
        elapsed = (time.perf_counter() - t0) * 1000
        return RequestResult(endpoint=path, method=method, status_code=0,
                             latency_ms=elapsed, error=str(exc))

    elapsed = (time.perf_counter() - t0) * 1000
    return RequestResult(endpoint=path, method=method, status_code=status,
                         latency_ms=elapsed, error=error)


# ── Worker ────────────────────────────────────────────────────────────────────

_results: List[RequestResult] = []
_results_lock = threading.Lock()
_stop_event = threading.Event()


def _worker(host: str, api_key: str) -> None:
    endpoint_idx = 0
    while not _stop_event.is_set():
        method, path = ENDPOINTS[endpoint_idx % len(ENDPOINTS)]
        result = _make_request(host, method, path, api_key)
        with _results_lock:
            _results.append(result)
        endpoint_idx += 1
        time.sleep(0.05)   # 20 rps max per worker — avoids hammering on a single machine


# ── Statistics ────────────────────────────────────────────────────────────────

def _percentile(sorted_values: list, p: float) -> float:
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def _compute_report(host: str, users: int, duration: int,
                    started_at: str, finished_at: str) -> LoadTestReport:
    all_latencies = [r.latency_ms for r in _results]
    failed = [r for r in _results if r.status_code == 0 or r.status_code >= 500 or r.error]
    successful = len(_results) - len(failed)
    total = len(_results)
    elapsed_s = max(1, duration)

    sorted_lat = sorted(all_latencies)
    p50 = _percentile(sorted_lat, 50)
    p95 = _percentile(sorted_lat, 95)
    p99 = _percentile(sorted_lat, 99)
    avg = sum(all_latencies) / max(1, len(all_latencies))
    error_rate = len(failed) / max(1, total)

    # Per-endpoint breakdown
    endpoints_stats = {}
    for ep in ENDPOINTS:
        path = ep[1].split("?")[0]
        ep_results = [r for r in _results if r.endpoint.split("?")[0] == path]
        ep_lats = sorted(r.latency_ms for r in ep_results)
        ep_errors = sum(1 for r in ep_results if r.error or r.status_code >= 500)
        endpoints_stats[path] = {
            "requests": len(ep_results),
            "errors": ep_errors,
            "p50_ms": round(_percentile(ep_lats, 50), 1),
            "p95_ms": round(_percentile(ep_lats, 95), 1),
            "avg_ms": round(sum(ep_lats) / max(1, len(ep_lats)), 1),
        }

    passed = error_rate < PASS_ERROR_RATE and p95 < PASS_P95_MS
    failure_reason = ""
    if not passed:
        reasons = []
        if error_rate >= PASS_ERROR_RATE:
            reasons.append(f"error_rate={error_rate*100:.1f}% >= {PASS_ERROR_RATE*100:.0f}%")
        if p95 >= PASS_P95_MS:
            reasons.append(f"p95={p95:.0f}ms >= {PASS_P95_MS}ms")
        failure_reason = "; ".join(reasons)

    return LoadTestReport(
        started_at=started_at,
        finished_at=finished_at,
        host=host,
        concurrent_users=users,
        duration_seconds=duration,
        total_requests=total,
        successful_requests=successful,
        failed_requests=len(failed),
        error_rate_pct=round(error_rate * 100, 2),
        p50_ms=round(p50, 1),
        p95_ms=round(p95, 1),
        p99_ms=round(p99, 1),
        avg_ms=round(avg, 1),
        min_ms=round(min(all_latencies, default=0), 1),
        max_ms=round(max(all_latencies, default=0), 1),
        throughput_rps=round(total / elapsed_s, 2),
        passed=passed,
        failure_reason=failure_reason,
        per_endpoint=endpoints_stats,
    )


# ── Main ──────────────────────────────────────────────────────────────────────

def run_load_test(host: str, users: int, duration: int, api_key: str) -> LoadTestReport:
    print(f"\nNarrative OS Load Test")
    print(f"  Host         : {host}")
    print(f"  Users        : {users}")
    print(f"  Duration     : {duration}s")
    print(f"  Endpoints    : {len(ENDPOINTS)}")
    print(f"  Pass criteria: error_rate < {PASS_ERROR_RATE*100:.0f}%, p95 < {PASS_P95_MS}ms\n")

    # Verify the server is reachable before starting
    print("Checking server reachability...", end=" ", flush=True)
    probe = _make_request(host, "GET", "/api/v1/health", api_key)
    if probe.error or probe.status_code == 0:
        print(f"FAIL\nServer not reachable: {probe.error or f'HTTP {probe.status_code}'}")
        print("Start the API with: python scripts/run_api.py")
        sys.exit(1)
    print(f"OK (HTTP {probe.status_code}, {probe.latency_ms:.0f}ms)\n")

    started_at = datetime.now(timezone.utc).isoformat()
    _stop_event.clear()
    _results.clear()

    print(f"Ramping up {users} concurrent users...", flush=True)
    with ThreadPoolExecutor(max_workers=users) as pool:
        futures = [pool.submit(_worker, host, api_key) for _ in range(users)]
        for elapsed in range(duration):
            time.sleep(1)
            with _results_lock:
                total = len(_results)
                errors = sum(1 for r in _results if r.error or r.status_code >= 500 or r.status_code == 0)
            print(
                f"\r  t={elapsed+1:3d}s | requests={total:5d} | errors={errors:4d} | "
                f"rps≈{total/(elapsed+1):.1f}     ",
                end="", flush=True,
            )
        _stop_event.set()

    finished_at = datetime.now(timezone.utc).isoformat()
    print("\n\nComputing statistics...")
    report = _compute_report(host, users, duration, started_at, finished_at)
    return report


def _print_report(report: LoadTestReport) -> None:
    status = "PASS" if report.passed else "FAIL"
    print(f"\n{'='*60}")
    print(f"  RESULT: {status}")
    print(f"{'='*60}")
    print(f"  Total requests : {report.total_requests}")
    print(f"  Successful     : {report.successful_requests}")
    print(f"  Failed         : {report.failed_requests}")
    print(f"  Error rate     : {report.error_rate_pct}%  (threshold: {PASS_ERROR_RATE*100:.0f}%)")
    print(f"  Throughput     : {report.throughput_rps} rps")
    print(f"\n  Latency (ms):")
    print(f"    p50  = {report.p50_ms}")
    print(f"    p95  = {report.p95_ms}  (threshold: {PASS_P95_MS}ms)")
    print(f"    p99  = {report.p99_ms}")
    print(f"    avg  = {report.avg_ms}")
    print(f"    min  = {report.min_ms}")
    print(f"    max  = {report.max_ms}")
    if report.failure_reason:
        print(f"\n  Failure reason : {report.failure_reason}")
    print(f"\n  Per-endpoint breakdown:")
    for ep, stats in report.per_endpoint.items():
        print(f"    {ep:<45} p95={stats['p95_ms']:6.0f}ms  err={stats['errors']}/{stats['requests']}")
    print(f"{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(description="Narrative OS API load test")
    parser.add_argument("--host", default=os.getenv("API_HOST", DEFAULT_HOST))
    parser.add_argument("--users", type=int, default=DEFAULT_USERS)
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION_S,
                        help="Test duration in seconds")
    parser.add_argument("--api-key", default=os.getenv("API_ADMIN_KEY", ""))
    parser.add_argument("--output", default="logs/load_test_report.json",
                        help="Path to write JSON report")
    parser.add_argument("--report-only", metavar="PATH",
                        help="Print an existing report and exit (no new test run)")
    args = parser.parse_args()

    if args.report_only:
        with open(args.report_only) as f:
            data = json.load(f)
        report = LoadTestReport(**data)
        _print_report(report)
        sys.exit(0 if report.passed else 1)

    report = run_load_test(args.host, args.users, args.duration, args.api_key)
    _print_report(report)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        json.dump(asdict(report), f, indent=2)
    print(f"Report saved: {out}\n")

    sys.exit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
