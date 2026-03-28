"""Analyst Brief Generator.

Produces a structured, comprehensive intelligence brief for a single narrative.
The brief aggregates all available signals into a format suitable for:
  - Human analyst review
  - API consumption  (JSON)
  - PDF export (via brief_to_pdf)
  - Dashboard display

Brief schema (all fields):
{
  "brief_id":        str  — unique identifier for this brief version
  "narrative_id":    int
  "generated_at":    ISO timestamp
  "version":         int  — increments each time brief is regenerated

  "headline": {
    "title":         str  — narrative title extracted from LLM label
    "risk_level":    str  — LOW / MEDIUM / HIGH / CRITICAL
    "lifecycle_state": str  — EMERGING / GROWING / PEAK / DECLINING / DORMANT
    "nti_score":     float | null
    "nti_tier":      str | null
    "confidence":    float | null
  }

  "summary":         str  — 2-3 sentence executive summary (from LLM label or generated)

  "signals": {
    "cib_score":          float | null
    "cib_signals":        list[str]
    "velocity":           float | null
    "platform_count":     int | null
    "source_tier_breakdown": {"HIGH": n, "MEDIUM": n, "LOW": n}
    "temporal_persistence": bool
  }

  "actors": [
    {
      "canonical_name":   str
      "risk_score":       float
      "risk_tier":        str
      "narrative_count":  int
      "cib_count":        int
      "platforms":        list[str]
      "history_count":    int   — narratives this actor appeared in
    }
  ]

  "lifecycle": {
    "current_state":  str
    "transitions":    [{from_state, to_state, trigger, velocity, created_at}]
  }

  "posts_sample":    list[str]  — first 5 representative posts

  "recommended_action":  str   — from LLM label or default by risk level
  "risk_factors":        list[str]  — from LLM label

  "sources": {
    "platforms":          list[str]
    "post_count":         int
  }
}
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id
from app.storage.brief_repository import (
    create_brief,
    get_latest_brief as load_latest_brief,
    get_next_brief_version,
)
from app.storage.narrative_ops_repository import (
    get_generated_narrative,
    get_latest_nti_score,
    get_narrative_lifecycle_history,
)
from app.storage.db_provider import connect, return_connection

logger = get_logger("analyst_brief")

# ── Default recommended actions by risk tier ──────────────────────────────────
_DEFAULT_ACTIONS = {
    "CRITICAL": "Immediate counter-narrative deployment required. Escalate to senior analyst. Notify stakeholders.",
    "HIGH":     "Prepare counter-narrative response within 4 hours. Monitor velocity for escalation.",
    "MEDIUM":   "Flag for analyst review. Schedule counter-narrative within 24 hours if velocity increases.",
    "LOW":      "Log and monitor. No immediate action required.",
}


# ── Brief generation ──────────────────────────────────────────────────────────

def generate_brief(narrative_id: int) -> Optional[Dict[str, Any]]:
    """Generate a full analyst brief for a narrative.

    Pulls data from: generated_narratives, nti_scores, actor_narrative_links,
    actor_identities, lifecycle_transitions, narrative_memory.

    Returns the brief as a dict, or None if the narrative is not found.
    Also persists the brief to analyst_briefs table.
    """
    conn = connect()
    try:
        tenant_id = get_tenant_id()
        # ── 1. Core narrative record ─────────────────────────────────────────
        narrative = get_generated_narrative(narrative_id)
        if narrative is None:
            return None

        label_raw = narrative.get("label") or ""
        posts: List[str] = _safe_json(narrative.get("posts_json"), [])
        raw_actors: List[str] = _safe_json(narrative.get("actors_json"), [])
        risk_level = narrative.get("risk_level") or "LOW"
        velocity = _safe_float(narrative.get("velocity"))
        lifecycle_state = narrative.get("lifecycle_state") or "EMERGING"

        # ── 2. Parse LLM label ───────────────────────────────────────────────
        label_parsed = _parse_label(label_raw)

        # ── 3. NTI score (most recent for this narrative) ────────────────────
        nti_row = get_latest_nti_score(narrative_id)
        nti_score = None
        nti_tier  = None
        nti_confidence = None
        nti_drivers: List[Dict] = []
        if nti_row:
            nti_score = _safe_float(nti_row.get("nti_score"))
            nti_confidence = _safe_float(nti_row.get("confidence"))
            nti_tier = nti_row.get("tier")
            nti_drivers = _safe_json(nti_row.get("drivers"), [])

        # ── 4. Actors from registry ──────────────────────────────────────────
        actor_rows = conn.execute(
            """
            SELECT ai.canonical_name, ai.risk_score, ai.risk_tier,
                   ai.narrative_count, ai.cib_count, ai.platforms
            FROM actor_narrative_links anl
            JOIN actor_identities ai ON ai.id = anl.actor_id
            WHERE anl.narrative_id = ? AND anl.tenant_id = ? AND ai.tenant_id = ?
            ORDER BY ai.risk_score DESC
            """,
            (narrative_id, tenant_id, tenant_id),
        ).fetchall()

        actors_enriched = []
        for ar in actor_rows:
            actors_enriched.append({
                "canonical_name":  ar[0],
                "risk_score":      _safe_float(ar[1]),
                "risk_tier":       ar[2] or "LOW",
                "narrative_count": ar[3] or 0,
                "cib_count":       ar[4] or 0,
                "platforms":       _safe_json(ar[5], []),
            })

        # Fall back to raw actor list if registry not yet populated
        if not actors_enriched and raw_actors:
            actors_enriched = [{"canonical_name": a, "risk_score": 0.0,
                                 "risk_tier": "LOW", "narrative_count": 0,
                                 "cib_count": 0, "platforms": []}
                                for a in raw_actors]

        # ── 5. Lifecycle history ─────────────────────────────────────────────
        lifecycle_transitions = get_narrative_lifecycle_history(narrative_id)

        # ── 6. Extract CIB signals from NTI drivers ──────────────────────────
        cib_score = None
        cib_signals_list: List[str] = []
        temporal_persistence = False
        for driver in nti_drivers:
            if isinstance(driver, dict) and driver.get("signal") == "cib":
                cib_score = driver.get("raw_value")
        # Also check label for CIB info
        if label_parsed.get("cib_score"):
            cib_score = label_parsed["cib_score"]
        if label_parsed.get("cib_signals"):
            cib_signals_list = label_parsed["cib_signals"]
            temporal_persistence = any(
                "TEMPORAL_PERSISTENCE" in s for s in cib_signals_list
            )

        # ── 7. Platform breakdown ────────────────────────────────────────────
        platforms = list({p for a in actors_enriched for p in a.get("platforms", []) if p})

        # ── 8. Source tier breakdown from NTI drivers ────────────────────────
        source_tiers: Dict[str, int] = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
        for driver in nti_drivers:
            if isinstance(driver, dict) and driver.get("signal") == "source_unreliability":
                # Tier breakdown is not stored in drivers directly — compute from actors
                pass

        # ── 9. Recommended action ────────────────────────────────────────────
        recommended_action = (
            label_parsed.get("recommended_action")
            or _DEFAULT_ACTIONS.get(risk_level.upper(), _DEFAULT_ACTIONS["LOW"])
        )

        risk_factors: List[str] = label_parsed.get("risk_factors") or []

        # ── 10. Executive summary ────────────────────────────────────────────
        summary = label_parsed.get("summary") or _default_summary(
            label_parsed.get("narrative_title", "Unknown narrative"),
            risk_level,
            len(posts),
            len(actors_enriched),
        )

        # ── 11. Assemble brief ───────────────────────────────────────────────
        try:
            from app.services.investigation_workspace import build_evidence_pack

            evidence_pack = build_evidence_pack(narrative_id)
        except Exception:
            evidence_pack = {}

        brief: Dict[str, Any] = {
            "brief_id":      str(uuid.uuid4()),
            "narrative_id":  narrative_id,
            "generated_at":  datetime.now(timezone.utc).isoformat(),
            "version":       get_next_brief_version(narrative_id),

            "headline": {
                "title":          label_parsed.get("narrative_title", f"Narrative #{narrative_id}"),
                "risk_level":     risk_level,
                "lifecycle_state": lifecycle_state,
                "nti_score":      nti_score,
                "nti_tier":       nti_tier,
                "confidence":     nti_confidence,
            },

            "summary": summary,

            "signals": {
                "cib_score":            cib_score,
                "cib_signals":          cib_signals_list,
                "velocity":             velocity,
                "platform_count":       len(platforms) or None,
                "source_tier_breakdown": source_tiers,
                "temporal_persistence": temporal_persistence,
            },

            "actors": actors_enriched,

            "lifecycle": {
                "current_state": lifecycle_state,
                "transitions":   lifecycle_transitions,
            },

            "posts_sample": posts[:5],

            "recommended_action": recommended_action,
            "risk_factors":       risk_factors,

            "sources": {
                "platforms":   platforms,
                "post_count":  len(posts),
            },
            "provenance": evidence_pack.get("provenance") or {},
            "evidence_pack_summary": evidence_pack.get("summary") or {},
        }

        # ── 12. Persist to analyst_briefs ────────────────────────────────────
        create_brief(narrative_id, brief)

        return brief

    except Exception as exc:
        logger.error("Brief generation failed for narrative %s: %s", narrative_id, exc, exc_info=True)
        return None
    finally:
        return_connection(conn)


def get_latest_brief(narrative_id: int) -> Optional[Dict[str, Any]]:
    """Return the most recent persisted brief for a narrative."""
    try:
        return load_latest_brief(narrative_id)
    except Exception as exc:
        logger.debug("Brief fetch failed: %s", exc)
        return None


# ── Internal helpers ──────────────────────────────────────────────────────────

def _parse_label(label_raw: str) -> Dict[str, Any]:
    """Best-effort parse of LLM label (may be JSON or plain text)."""
    if not label_raw:
        return {}
    try:
        cleaned = str(label_raw).replace("```json", "").replace("```", "").strip()
        # LLM labels are stored as JSON strings from narrative_labeler.parse_label
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except Exception:
        try:
            cleaned = str(label_raw).replace("```json", "").replace("```", "").strip()
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                data = json.loads(cleaned[start : end + 1])
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    # Plain-text fallback — extract title from first line
    title = str(label_raw).split("\n")[0][:120].strip()
    return {"narrative_title": title}


def _default_summary(title: str, risk: str, post_count: int, actor_count: int) -> str:
    return (
        f"This narrative ('{title}') has been classified as {risk} risk based on "
        f"{post_count} collected posts across {actor_count} attributed actor(s). "
        f"Full signal analysis and recommended response are outlined below."
    )


def _safe_json(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return default


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except Exception:
        return None
