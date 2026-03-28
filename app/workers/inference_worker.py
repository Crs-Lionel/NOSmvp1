"""Inference worker — scheduled ontology relationship inference.

Runs all relationship inference passes on a regular cadence (every 6 hours
by default) so the ontology graph stays fresh without requiring manual triggers.

Passes executed each cycle:
  1. infer_co_occurrence_edges    — CO_OCCURS (Actor ↔ Actor)
  2. infer_originator_edges       — ORIGINATES (Actor → Narrative)
  3. infer_influence_edges        — INFLUENCES (Actor → Actor)
  4. infer_location_edges         — OBSERVED_IN (Narrative → Location)
  5. infer_effectiveness_edges    — updates Action outcomes after 72h
  6. infer_trigger_edges          — TRIGGERS (Event → Narrative)

Also evaluates pending trajectory follow-ups (T+24h / T+72h snapshots)
so action outcomes are updated promptly.

Can be run:
  - Standalone: python -m app.workers.inference_worker
  - As a thread alongside the main pipeline workers
  - Triggered manually via POST /api/v1/admin/ontology/infer
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from app.services.logger import get_logger
from app.storage.db_provider import connect, return_connection

logger = get_logger("inference_worker")

# Default run interval — 6 hours
DEFAULT_INTERVAL_SECONDS = 6 * 60 * 60


def run_once() -> dict:
    """Run all inference passes once. Returns summary dict."""
    started_at = datetime.now(timezone.utc).isoformat()
    summary: dict = {"started_at": started_at}

    conn = connect()
    try:
        cur = conn.cursor()

        # ── Relationship inference ────────────────────────────────────────────
        try:
            from app.ontology.relationship_inference import run_inference
            inference_summary = run_inference(cur)
            summary["inference"] = inference_summary
            conn.commit()
            logger.info(
                "Inference complete — edges written: %d",
                inference_summary.get("total_edges", 0),
            )
        except Exception as exc:
            logger.warning("Relationship inference failed: %s", exc)
            summary["inference_error"] = str(exc)

    finally:
        return_connection(conn)

    # ── Trajectory follow-ups (T+24h / T+72h snapshots + action outcomes) ────
    try:
        from app.services.trajectory_recorder import evaluate_pending_snapshots
        traj_summary = evaluate_pending_snapshots()
        summary["trajectory_followups"] = traj_summary
        logger.info("Trajectory follow-ups evaluated: %s", traj_summary)
    except Exception as exc:
        logger.debug("Trajectory follow-up evaluation failed: %s", exc)
        summary["trajectory_error"] = str(exc)

    summary["completed_at"] = datetime.now(timezone.utc).isoformat()
    return summary


def run_loop(interval_seconds: int = DEFAULT_INTERVAL_SECONDS) -> None:
    """Run inference in a loop with the given interval. Blocks forever."""
    logger.info(
        "Inference worker started — interval=%dh",
        interval_seconds // 3600,
    )
    while True:
        try:
            result = run_once()
            edges = result.get("inference", {}).get("total_edges", 0)
            followups = result.get("trajectory_followups", {}).get("evaluated", 0)
            logger.info(
                "Inference cycle done — edges=%d followups=%d",
                edges, followups,
            )
        except Exception as exc:
            logger.error("Inference worker cycle failed: %s", exc)

        time.sleep(interval_seconds)


if __name__ == "__main__":
    run_loop()
