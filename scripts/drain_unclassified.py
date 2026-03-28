#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import validate_runtime_config
from app.intelligence.narrative_detector import classify_narratives
from app.config.llm_config import MODEL
from app.services.logger import get_logger
from app.storage.narrative_repository import get_unclassified_activity

logger = get_logger("drain_unclassified")


def drain(
    *,
    batch_runs: int = 1,
    batch_limit: int = 20,
    max_runtime_seconds: float | None = None,
    model: str = MODEL,
) -> dict:
    _, before_total = get_unclassified_activity(limit=1)
    started = time.monotonic()
    runs_completed = processed = updated = failed = 0

    for _ in range(batch_runs):
        remaining = None
        if max_runtime_seconds is not None:
            remaining = max_runtime_seconds - (time.monotonic() - started)
            if remaining <= 0:
                break

        result = classify_narratives(
            limit=batch_limit,
            model=model,
            max_runtime_seconds=remaining,
        )
        runs_completed += 1
        processed += result["processed"]
        updated += result["updated"]
        failed += result["failed"]

        if result["processed"] == 0:
            break

    _, after_total = get_unclassified_activity(limit=1)
    return {
        "before_unclassified": before_total,
        "after_unclassified": after_total,
        "processed_estimate": max(0, before_total - after_total),
        "batch_runs_requested": batch_runs,
        "batch_runs_completed": runs_completed,
        "batch_limit": batch_limit,
        "processed": processed,
        "updated": updated,
        "failed": failed,
        "model": model,
        "max_runtime_seconds": max_runtime_seconds,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Drain unclassified activity in classify_narratives batches")
    parser.add_argument("--batch-runs", type=int, default=1, help="How many classification batches to run")
    parser.add_argument("--batch-limit", type=int, default=20, help="Records to fetch per batch")
    parser.add_argument("--max-runtime-seconds", type=float, default=None, help="Optional wall-clock budget for this drain run")
    parser.add_argument("--model", default=MODEL, help="LLM model to use for classification")
    args = parser.parse_args()

    validate_runtime_config(require_openrouter=True, require_dashboard_credentials=False)
    result = drain(
        batch_runs=args.batch_runs,
        batch_limit=args.batch_limit,
        max_runtime_seconds=args.max_runtime_seconds,
        model=args.model,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
