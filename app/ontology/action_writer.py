"""Action writer — persists analyst actions as typed ontology objects.

Called after every deployment (approved or logged) to record the action
in the ont_actions table and write RESPONDED_TO / TARGETED_ACTOR edges.

This closes the intelligence-to-action loop in the ontology graph:
  Narrative → [detected] → Action → [RESPONDED_TO] → Narrative
                                  → [TARGETED_ACTOR] → Actor

Once Action nodes exist, the system can answer:
  - "What responses were deployed against narrative X?"
  - "Which actions were effective (NTI declined post-deployment)?"
  - "What is the average response time from detection to action?"
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.ontology.pipeline_writer import upsert_relationship
from app.services.logger import get_logger

logger = get_logger("action_writer")


def _action_id(narrative_id: str, action_type: str, deployed_at: str) -> str:
    """Stable action ID from narrative + type + timestamp."""
    key = f"{narrative_id}|{action_type}|{deployed_at}"
    return hashlib.md5(key.encode()).hexdigest()


def write_action(
    cursor,
    *,
    narrative_id: str,
    action_type: str = "COUNTER",
    channel: Optional[str] = None,
    content_format: Optional[str] = None,
    status: str = "DEPLOYED",
    outcome: str = "UNKNOWN",
    nti_at_action: Optional[float] = None,
    deployment_id: Optional[str] = None,
    post_url: Optional[str] = None,
    reach_estimate: int = 0,
    actor_ids: Optional[List[str]] = None,
    tenant_id: str = "default",
) -> Optional[str]:
    """Write an Action node and its relationships to the ontology.

    Args:
        cursor:         Active DB cursor.
        narrative_id:   Ontology narrative ID (ont_narratives.id).
        action_type:    COUNTER / ALERT / ESCALATE / MONITOR / SUPPRESS.
        channel:        Deployment channel (twitter, reddit, etc.).
        content_format: Content format deployed (social_post, thread, etc.).
        status:         DEPLOYED / PENDING / FAILED.
        outcome:        EFFECTIVE / INEFFECTIVE / UNKNOWN / PENDING_EVAL.
        nti_at_action:  NTI score snapshot at time of action.
        deployment_id:  FK to deployment_records table.
        post_url:       Live URL of deployed post.
        reach_estimate: Estimated reach of the deployed content.
        actor_ids:      Ontology actor IDs targeted by this action.
        tenant_id:      Tenant scope for multi-tenant isolation.

    Returns:
        action_id (str) or None on failure.
    """
    now = datetime.now(timezone.utc).isoformat()
    action_id = _action_id(narrative_id, action_type, now)

    try:
        cursor.execute(
            """
            INSERT INTO ont_actions
                (id, action_type, narrative_id, channel, content_format,
                 status, outcome, nti_at_action, deployment_id, post_url,
                 reach_estimate, deployed_at, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                status     = EXCLUDED.status,
                outcome    = EXCLUDED.outcome,
                updated_at = EXCLUDED.updated_at
            """,
            (
                action_id, action_type.upper(), narrative_id, channel,
                content_format, status, outcome, nti_at_action,
                deployment_id, post_url, reach_estimate,
                now, now, now,
            ),
        )
    except Exception as exc:
        logger.debug("Action upsert Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                """
                INSERT OR IGNORE INTO ont_actions
                    (id, action_type, narrative_id, channel, content_format,
                     status, outcome, nti_at_action, deployment_id, post_url,
                     reach_estimate, deployed_at, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    action_id, action_type.upper(), narrative_id, channel,
                    content_format, status, outcome, nti_at_action,
                    deployment_id, post_url, reach_estimate,
                    now, now, now,
                ),
            )
        except Exception as exc2:
            logger.warning("Action upsert failed: %s", exc2)
            return None

    # ── RESPONDED_TO edge: Action → Narrative ────────────────────────────────
    upsert_relationship(
        cursor,
        from_id=action_id,
        from_type="ACTION",
        to_id=narrative_id,
        to_type="NARRATIVE",
        rel_type="RESPONDED_TO",
        strength=1.0,
        source="action_writer",
        evidence={
            "action_type": action_type,
            "channel": channel,
            "nti_at_action": nti_at_action,
        },
    )

    # ── TARGETED_ACTOR edges: Action → Actor ─────────────────────────────────
    for actor_id in (actor_ids or []):
        upsert_relationship(
            cursor,
            from_id=action_id,
            from_type="ACTION",
            to_id=actor_id,
            to_type="ACTOR",
            rel_type="TARGETED_ACTOR",
            strength=1.0,
            source="action_writer",
        )

    logger.debug(
        "Action written: id=%s type=%s narrative=%s channel=%s",
        action_id[:8], action_type, narrative_id[:8], channel,
    )
    return action_id


def update_action_outcome(
    cursor,
    action_id: str,
    outcome: str,
    nti_72h_post: Optional[float] = None,
) -> bool:
    """Update action outcome after NTI trajectory measurement.

    Called by trajectory_recorder 72h after deployment.

    Args:
        action_id:    ont_actions.id
        outcome:      EFFECTIVE / INEFFECTIVE / UNKNOWN
        nti_72h_post: NTI score 72h after the action.

    Returns:
        True on success.
    """
    now = datetime.now(timezone.utc).isoformat()
    try:
        cursor.execute(
            """
            UPDATE ont_actions
            SET outcome = %s,
                nti_72h_post = %s,
                nti_delta = CASE
                    WHEN nti_at_action IS NOT NULL AND %s IS NOT NULL
                    THEN nti_at_action - %s
                    ELSE NULL
                END,
                updated_at = %s
            WHERE id = %s
            """,
            (outcome, nti_72h_post, nti_72h_post, nti_72h_post, now, action_id),
        )
        return True
    except Exception as exc:
        logger.debug("Action outcome update Postgres failed: %s — trying SQLite", exc)
        try:
            cursor.execute(
                "UPDATE ont_actions SET outcome=?, nti_72h_post=?, updated_at=? WHERE id=?",
                (outcome, nti_72h_post, now, action_id),
            )
            return True
        except Exception as exc2:
            logger.warning("Action outcome update failed: %s", exc2)
            return False


def get_actions_for_narrative(
    cursor,
    narrative_id: str,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Return all actions taken against a narrative, ordered by deployed_at desc."""
    try:
        cursor.execute(
            """
            SELECT id, action_type, channel, content_format, status, outcome,
                   nti_at_action, nti_72h_post, nti_delta, post_url,
                   reach_estimate, deployed_at
            FROM ont_actions
            WHERE narrative_id = %s
            ORDER BY deployed_at DESC NULLS LAST
            LIMIT %s
            """,
            (narrative_id, limit),
        )
    except Exception:
        try:
            cursor.execute(
                """
                SELECT id, action_type, channel, content_format, status, outcome,
                       nti_at_action, nti_72h_post, nti_delta, post_url,
                       reach_estimate, deployed_at
                FROM ont_actions
                WHERE narrative_id = ?
                ORDER BY deployed_at DESC
                LIMIT ?
                """,
                (narrative_id, limit),
            )
        except Exception:
            logger.exception("get_actions_for_narrative failed")
            return []

    rows = cursor.fetchall() or []
    return [
        {
            "id":             r[0],
            "action_type":    r[1],
            "channel":        r[2],
            "content_format": r[3],
            "status":         r[4],
            "outcome":        r[5],
            "nti_at_action":  r[6],
            "nti_72h_post":   r[7],
            "nti_delta":      r[8],
            "post_url":       r[9],
            "reach_estimate": r[10],
            "deployed_at":    r[11].isoformat() if r[11] else None,
        }
        for r in rows
    ]
