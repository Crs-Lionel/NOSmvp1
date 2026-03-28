"""Migration 0026 — Action nodes (Response as graph object).

Makes analyst actions (approvals, deployments) typed ontology objects
so the full intelligence-to-action cycle is visible and queryable in
the graph.

New table:
  ont_actions — Action objects (COUNTER / ALERT / ESCALATE / MONITOR)

New relationship types:
  RESPONDED_TO   (Action → Narrative)  — this action targeted this narrative
  TARGETED_ACTOR (Action → Actor)      — this action targeted this actor

Design:
  - Without Action objects, the system cannot answer: "what responses were
    taken against this narrative, and did they work?" — the loop is broken.
  - Effectiveness is measured by correlating pre/post NTI delta with actions.
"""

from __future__ import annotations


def apply(cursor) -> None:
    """Apply migration 0026 — idempotent, safe to re-run."""

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ont_actions (
            id              TEXT        PRIMARY KEY,
            -- Action type: COUNTER / ALERT / ESCALATE / MONITOR / SUPPRESS
            action_type     TEXT        NOT NULL    DEFAULT 'COUNTER',
            -- Target narrative
            narrative_id    TEXT,
            -- Analyst or system actor who initiated
            actor_id        TEXT,
            -- Deployment channel used (twitter, telegram, etc.)
            channel         TEXT,
            -- Content format deployed (social_post, thread, article, etc.)
            content_format  TEXT,
            -- Workflow status
            status          TEXT        NOT NULL    DEFAULT 'PENDING',
            -- EFFECTIVE / INEFFECTIVE / UNKNOWN / PENDING_EVAL
            outcome         TEXT                    DEFAULT 'UNKNOWN',
            -- NTI score at time of action (for before/after comparison)
            nti_at_action   REAL,
            -- NTI score 72h after action (populated by trajectory_recorder)
            nti_72h_post    REAL,
            -- Computed delta (nti_at_action - nti_72h_post); positive = improvement
            nti_delta       REAL,
            -- Platform deployment metadata
            deployment_id   TEXT,
            post_url        TEXT,
            reach_estimate  INTEGER     DEFAULT 0,
            deployed_at     TIMESTAMP WITH TIME ZONE,
            created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Indexes for the most common query patterns
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_actions_narrative
        ON ont_actions (narrative_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_actions_status
        ON ont_actions (status)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ont_actions_deployed_at
        ON ont_actions (deployed_at)
    """)
