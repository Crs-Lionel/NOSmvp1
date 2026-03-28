import sys
import os

# allow imports from project root
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import validate_runtime_config
from app.storage.database import init_db
from app.pipeline.ingestion_pipeline import run_ingestion
from app.intelligence.narrative_detector import classify_narratives
from app.pipeline.narrative_pipeline import run_narrative_pipeline
from app.intelligence.radar_report import run_radar
from app.workers.run_workers import start_workers
from app.services.logger import get_logger
from app.services.tracing import start_trace

logger = get_logger("pipeline")

def run():
    validate_runtime_config(require_openrouter=True)

    with start_trace(correlation_id="pipeline-run"):
        logger.info("Pipeline starting")
        logger.info("Step 0: Initializing database")
        init_db()

        logger.info("Step 1: Starting workers")
        workers = start_workers()
        logger.info("Workers started: %s", ", ".join(workers))

        logger.info("Step 2: Running ingestion pipeline")
        ingestion_summary = run_ingestion()
        logger.info("Ingestion summary: %s", ingestion_summary)

        logger.info("Step 3: Classifying narratives")
        classify_narratives()

        logger.info("Step 4: Narrative intelligence pipeline")
        run_narrative_pipeline()

        logger.info("Step 5: Narrative radar")
        run_radar()

        logger.info("Step 6: Alert check")
        try:
            from app.services.alerting import check_and_fire_alerts
            alert_summary = check_and_fire_alerts()
            if alert_summary["critical"] > 0:
                logger.warning(
                    "PIPELINE ALERT: %d CRITICAL narrative threat(s) detected",
                    alert_summary["critical"],
                )
            logger.info(
                "Alert summary: critical=%d warning=%d",
                alert_summary["critical"], alert_summary["warning"],
            )
        except Exception as _alert_exc:
            logger.warning("Alert check failed (non-fatal): %s", _alert_exc)

        logger.info("Step 7: ROI metrics + trajectory collection")
        try:
            from app.services.roi_metrics import compute_roi_metrics
            roi = compute_roi_metrics(hours_back=168, pipeline_run_id="pipeline-run")
            logger.info(
                "ROI: detected=%d deployed=%d mttd=%s mttr=%s effectiveness=%.0f%%",
                roi.get("narratives_detected", 0),
                roi.get("narratives_deployed", 0),
                roi.get("mttd_label", "N/A"),
                roi.get("mttr_label", "N/A"),
                roi.get("effectiveness_rate", 0.0) * 100,
            )
            from app.services.trajectory_tracker import collect_pending_snapshots
            traj = collect_pending_snapshots()
            if any(traj.values()):
                logger.info("Trajectory snapshots collected: %s", traj)
        except Exception as _roi_exc:
            logger.warning("ROI metrics failed (non-fatal): %s", _roi_exc)

        logger.info("Pipeline finished")


if __name__ == "__main__":
    run()
