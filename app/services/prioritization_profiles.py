from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import yaml

from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres
from app.services.tenant_context import tenant_clause


def get_prioritization_profiles() -> Dict[str, Any]:
    config = _load_config()
    return {
        "default_profile": config.get("default_profile", "balanced"),
        "profiles": config.get("profiles", []),
    }


def get_mission_watchlists() -> List[Dict[str, Any]]:
    config = _load_config()
    return list(config.get("mission_watchlists", []))


def evaluate_threshold_alerts(profile_id: str | None = None) -> Dict[str, Any]:
    config = _load_config()
    profiles = {profile["id"]: profile for profile in config.get("profiles", [])}
    active_profile = profiles.get(profile_id or config.get("default_profile", "balanced"), {})
    thresholds = active_profile.get("thresholds", {})
    alerts: List[Dict[str, Any]] = []

    narratives = _load_recent_narratives()
    for narrative in narratives:
        if float(narrative.get("velocity") or 0) >= float(thresholds.get("surge_velocity", 3.0)):
            alerts.append(_alert("surge", narrative, f"Velocity {float(narrative.get('velocity') or 0):.2f} exceeds surge threshold"))
        if int(narrative.get("platform_count") or 0) >= int(thresholds.get("cross_platform_min", 3)):
            alerts.append(_alert("cross_platform_spread", narrative, f"Observed across {int(narrative.get('platform_count') or 0)} platforms"))
        if int(narrative.get("mutation_count") or 0) >= int(thresholds.get("mutation_events", 1)):
            alerts.append(_alert("mutation", narrative, f"{int(narrative.get('mutation_count') or 0)} mutation event(s) detected"))
        if int(narrative.get("high_risk_actor_count") or 0) >= int(thresholds.get("high_risk_actor_count", 1)):
            alerts.append(_alert("high_risk_actor_linkage", narrative, "Linked to high-risk actor(s)"))
        if int(narrative.get("campaign_active") or 0) >= int(thresholds.get("campaign_recurrence", 1)):
            alerts.append(_alert("campaign_recurrence", narrative, "Campaign recurrence signal present"))

    return {
        "profile_id": active_profile.get("id", profile_id or "balanced"),
        "alerts": alerts,
        "count": len(alerts),
    }


def _load_recent_narratives() -> List[Dict[str, Any]]:
    conn = connect()
    try:
        ph = "%s" if is_postgres() else "?"
        gn_clause, gn_params = tenant_clause("gn", placeholder=ph)
        ns_clause, ns_params = tenant_clause("ns", placeholder=ph)
        rows = execute(
            conn,
            f"""
            SELECT
                gn.id,
                gn.risk_level,
                gn.velocity,
                COALESCE(ns.nti_score, 0) AS nti_score,
                (
                    SELECT COUNT(*)
                    FROM narrative_mutations nm
                    WHERE nm.narrative_id = gn.id
                ) AS mutation_count,
                (
                    SELECT COUNT(*)
                    FROM actor_narrative_links anl
                    JOIN actor_identities ai ON ai.id = anl.actor_id
                    WHERE anl.narrative_id = gn.id
                      AND ai.risk_tier IN ('HIGH', 'CRITICAL')
                      AND anl.tenant_id = gn.tenant_id
                      AND ai.tenant_id = gn.tenant_id
                ) AS high_risk_actor_count,
                (
                    SELECT COUNT(*)
                    FROM campaign_tracker ct
                    WHERE ct.narrative_id = gn.id
                      AND ct.tenant_id = gn.tenant_id
                ) AS campaign_active,
                (
                    SELECT COUNT(DISTINCT platform)
                    FROM ont_spreads_on oso
                    WHERE oso.src_id = CAST(gn.id AS TEXT)
                ) AS platform_count
            FROM generated_narratives gn
            LEFT JOIN nti_scores ns
              ON ns.narrative_id = CAST(gn.id AS TEXT)
             AND {ns_clause}
            WHERE {gn_clause}
            ORDER BY COALESCE(ns.nti_score, 0) DESC, gn.created_at DESC
            LIMIT 100
            """,
            (*ns_params, *gn_params),
        ).fetchall()
        return [dict(row) for row in rows]
    except Exception:
        return []
    finally:
        return_connection(conn)


def _alert(category: str, narrative: Dict[str, Any], reason: str) -> Dict[str, Any]:
    return {
        "category": category,
        "narrative_id": narrative.get("id"),
        "risk_level": narrative.get("risk_level"),
        "nti_score": narrative.get("nti_score"),
        "reason": reason,
    }


def _load_config() -> Dict[str, Any]:
    path = Path(__file__).resolve().parent.parent / "config" / "prioritization_profiles.yaml"
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}
