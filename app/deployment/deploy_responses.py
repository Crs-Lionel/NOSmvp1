"""deploy_responses.py — M3 deployment entry point.

Replaces the old stub (log-to-file only) with the full DeploymentEngine.

Called by:
  - narrative_pipeline._process_cluster()  — after content generation
  - API: POST /api/v1/deploy

The pipeline flow is:
  1. generate_response()       → single default-format text (legacy, kept for compat)
  2. generate_all_formats()    → all 7 formats → content_formats table, status=PENDING
  3. deploy_response()         → immediately deploys only the logfile channel
                                 (real channels require analyst approval)
  4. Analyst reviews queue     → approves formats via API
  5. engine.deploy()           → deploys to all configured channels

This file provides backward-compatible `deploy_response()` that:
  - Always writes to logfile (audit trail)
  - Records a deployment record
  - Does NOT deploy to live channels (requires approval)
"""

from __future__ import annotations

from typing import Optional

from app.deployment.deployment_engine import DeploymentEngine
from app.services.logger import get_logger
from app.storage.narrative_ops_repository import create_deployment_record

logger = get_logger("deploy_responses")

# Singleton engine — instantiated once, reused per process
_engine: Optional[DeploymentEngine] = None


def _get_engine() -> DeploymentEngine:
    global _engine
    if _engine is None:
        _engine = DeploymentEngine()
    return _engine


def deploy_response(
    narrative_label: str,
    response: str,
    narrative_id: Optional[int] = None,
    response_id: Optional[int] = None,
    channel: str = "logfile",
) -> None:
    """Backward-compatible deploy entry point.

    Writes to logfile audit trail immediately.
    Multi-format / multi-channel deployment happens after analyst approval
    via DeploymentEngine.deploy(narrative_id).
    """
    logger.info("Narrative detected: %s", str(narrative_label)[:120])
    logger.info("Counter response: %s", str(response)[:200])

    # Always write to logfile (audit trail)
    from app.deployment.channels.logfile import LogfileChannel
    logfile = LogfileChannel()
    logfile.publish(
        content=response,
        format_type="default",
        narrative_id=narrative_id or 0,
        metadata={"narrative_label": str(narrative_label)[:200]},
    )

    if narrative_id is not None and response_id is not None:
        create_deployment_record(
            narrative_id=narrative_id,
            response_id=response_id,
            channel=channel,
            deployment_status="logged",
        )


def deploy_approved(
    narrative_id: int,
    format_ids: Optional[list] = None,
    channel_filter: Optional[list] = None,
    ont_narrative_id: Optional[str] = None,
    ont_actor_ids: Optional[list] = None,
    nti_at_action: Optional[float] = None,
) -> dict:
    """Deploy all APPROVED formats for a narrative to live channels.

    Called by the API after analyst approval.
    Returns a summary dict.

    Args:
        ont_narrative_id: Ontology narrative ID for Action node creation.
        ont_actor_ids:    Ontology actor IDs targeted by this action.
        nti_at_action:    NTI score snapshot at time of deployment.
    """
    engine = _get_engine()
    summary = engine.deploy(
        narrative_id=narrative_id,
        format_ids=format_ids,
        channel_filter=channel_filter,
    )

    # ── Phase 5: Write Action node to ontology ────────────────────────────────
    if ont_narrative_id:
        try:
            from app.storage.database import get_cursor
            from app.ontology.action_writer import write_action
            with get_cursor() as cursor:
                for ch in (summary.successful_channels or []):
                    write_action(
                        cursor,
                        narrative_id=ont_narrative_id,
                        action_type="COUNTER",
                        channel=ch,
                        status="DEPLOYED",
                        outcome="UNKNOWN",
                        nti_at_action=nti_at_action,
                        deployment_id=str(narrative_id),
                        reach_estimate=0,
                        actor_ids=ont_actor_ids or [],
                    )
        except Exception as exc:
            logger.debug("Action node write skipped: %s", exc)

    return {
        "narrative_id":         summary.narrative_id,
        "formats_attempted":    summary.formats_attempted,
        "successful_channels":  summary.successful_channels,
        "failed_channels":      summary.failed_channels,
        "deployed_at":          summary.deployed_at,
    }
