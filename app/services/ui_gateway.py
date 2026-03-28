from __future__ import annotations

from typing import Any, Dict, List

from app.intelligence.narrative_labeler import parse_label
from app.services.approval_queue import get_approval_stats, get_pending_approvals
from app.services.approval_rules import evaluate_approval_rules
from app.services.investigation_workspace import (
    build_evidence_pack,
    list_annotations,
    list_snapshots,
)
from app.services.narrative_priority import get_priority_explanation
from app.services.research_pack_builder import build_research_pack
from app.services.response_effectiveness import (
    get_effectiveness_methodology,
    get_effectiveness_summary,
)
from app.services.response_learning import get_narrative_response_learnings
from app.services.response_runs import list_response_runs
from app.services.runtime_capabilities import get_runtime_capabilities
from app.services.tenant_context import get_tenant_id, is_multi_tenant_enabled
from app.services.trust_scorecards import get_trust_scorecards
from app.intelligence.nti import get_nti_score, list_nti_scores
from app.storage.narrative_ops_repository import (
    get_generated_narrative,
    get_latest_nti_score,
    get_narrative_lifecycle_history,
    list_generated_narratives,
    list_response_deployments,
)
from app.storage.run_history_repository import get_recent_collector_runs, get_run_summary
from app.storage.worker_state_repository import get_worker_state, get_worker_state_summary


ROLE_MODES = [
    {"id": "analyst", "label": "Analyst", "description": "Full investigation and response workflow."},
    {"id": "executive", "label": "Executive", "description": "Reduced-density mission summary and impact view."},
    {"id": "operator", "label": "Operator", "description": "Deployment, approval, and action-focused workflow."},
    {"id": "admin", "label": "Admin", "description": "System health, trust, policy, and tenant administration."},
]


def get_command_summary(limit: int = 12) -> Dict[str, Any]:
    frame, total = list_generated_narratives(limit=limit, offset=0)
    narratives = [_decorate_narrative(record) for record in frame.fillna("").to_dict(orient="records")]
    top_threats = []
    for narrative in narratives[:limit]:
        priority = get_priority_explanation(int(narrative["id"]))
        top_threats.append(
            {
                **narrative,
                "priority": priority,
                "recommended_next_action": priority.get("recommended_action") or narrative.get("recommended_action"),
                "why_it_matters": _why_it_matters(narrative, priority),
            }
        )

    approvals = [_normalize_approval_item(item) for item in get_pending_approvals(limit=8)]
    trust = get_trust_scorecards()
    effectiveness = get_effectiveness_summary()
    runtime = get_runtime_capabilities()
    underperforming = [
        item for item in (effectiveness.get("by_strategy") or [])
        if str(item.get("status") or "").lower() == "ineffective"
    ]

    return {
        "workspace": "command",
        "tenant": _tenant_context(),
        "summary": {
            "narratives_visible": total,
            "pending_approvals": len(approvals),
            "underperforming_strategies": len(underperforming),
            "ready_sources": runtime.get("catalog_summary", {}).get("ready_sources", 0),
            "trust_status": _overall_status(trust.get("scorecards") or []),
        },
        "top_threats": top_threats,
        "pending_approvals": approvals,
        "underperforming_responses": underperforming[:6],
        "freshness": {
            "runtime": runtime.get("catalog_summary", {}),
            "trust": trust.get("summary", {}),
            "approval_stats": get_approval_stats(),
        },
        "routes": {
            "command": "/command",
            "system": "/system",
            "admin": "/admin",
        },
    }


def get_deployment_detail(deployment_id: int) -> Dict[str, Any]:
    """Return a single deployment record enriched with narrative title."""
    frame, _ = list_response_deployments(limit=500, offset=0)
    if frame.empty or "id" not in frame.columns:
        raise ValueError(f"Deployment {deployment_id} not found")
    match = frame[frame["id"] == deployment_id]
    if match.empty:
        raise ValueError(f"Deployment {deployment_id} not found")
    record = match.iloc[0].fillna("").to_dict()
    narrative_id = int(record.get("narrative_id") or 0)
    narrative_title = None
    if narrative_id:
        try:
            narrative_record = get_generated_narrative(narrative_id)
            if narrative_record:
                decorated = _decorate_narrative(narrative_record)
                narrative_title = decorated.get("title")
        except Exception:
            pass
    return {
        "id": record.get("id"),
        "narrative_id": narrative_id,
        "narrative_title": narrative_title or f"Narrative {narrative_id}",
        "response_id": record.get("response_id"),
        "channel": record.get("channel"),
        "deployment_status": record.get("deployment_status"),
        "created_at": record.get("created_at"),
        "narrative_route": f"/narratives/{narrative_id}/measure" if narrative_id else None,
    }


def get_campaign_detail(campaign_id: str) -> Dict[str, Any]:
    """Return a single campaign profile enriched with linked narrative titles."""
    import json as _json
    from app.intelligence.campaign_tracker import get_active_campaigns

    campaigns = get_active_campaigns(limit=200)
    campaign = next(
        (
            c for c in campaigns
            if str(c.get("campaign_id") or c.get("id") or "") == str(campaign_id)
        ),
        None,
    )
    if campaign is None:
        raise ValueError(f"Campaign {campaign_id!r} not found")

    # Parse any JSON-encoded list fields that come back as strings
    for field in ("top_actors", "platforms", "run_intervals_hours"):
        val = campaign.get(field)
        if isinstance(val, str):
            try:
                campaign[field] = _json.loads(val)
            except Exception:
                campaign[field] = []

    # Attempt to fetch narratives linked to this campaign
    linked_narratives: List[Dict[str, Any]] = []
    try:
        from app.storage.db_provider import connect, return_connection
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, narrative_title, risk_level, created_at "
                    "FROM narrative_records WHERE campaign_id = ? LIMIT 20",
                    (campaign_id,),
                )
                rows = cur.fetchall()
                if rows:
                    cols = [d[0] for d in cur.description]
                    linked_narratives = [dict(zip(cols, row)) for row in rows]
        finally:
            return_connection(conn)
    except Exception:
        pass

    # Also try with %s placeholder for postgres
    if not linked_narratives:
        try:
            from app.storage.db_provider import connect, return_connection
            conn = connect()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, narrative_title, risk_level, created_at "
                        "FROM narrative_records WHERE campaign_id = %s LIMIT 20",
                        (campaign_id,),
                    )
                    rows = cur.fetchall()
                    if rows:
                        cols = [d[0] for d in cur.description]
                        linked_narratives = [dict(zip(cols, row)) for row in rows]
            finally:
                return_connection(conn)
        except Exception:
            pass

    return {
        "campaign_id": campaign_id,
        "campaign": campaign,
        "linked_narratives": linked_narratives,
    }


def get_campaigns_ui() -> Dict[str, Any]:
    """Aggregate campaign intelligence for the SPA campaigns view."""
    from app.intelligence.narrative_campaigns import get_campaign_threat_summary
    from app.intelligence.narrative_actor_graph import summarize_actor_network

    summary = get_campaign_threat_summary()
    campaigns = summary.get("campaigns") or []

    # Enrich each campaign with a narrative-linked route
    enriched = []
    for c in campaigns:
        enriched.append({
            **c,
            "display_id": str(c.get("id") or c.get("campaign_id") or "unknown"),
        })

    # Actor network across all campaigns
    actor_lists = [c.get("top_actors", []) for c in campaigns if c.get("top_actors")]
    try:
        actor_network = summarize_actor_network(actor_lists) if actor_lists else {}
    except Exception:
        actor_network = {}

    return {
        "workspace": "campaigns",
        "active_campaigns": summary.get("active_campaigns", 0),
        "has_critical": summary.get("has_critical", False),
        "campaigns": enriched,
        "actor_network_summary": actor_network,
    }


def get_brief_for_narrative(narrative_id: int) -> Dict[str, Any]:
    """Return the latest analyst brief for a narrative, synthesising one if absent."""
    from app.storage.brief_repository import get_latest_brief

    brief = get_latest_brief(narrative_id)
    narrative = _require_narrative(narrative_id)
    evidence = build_evidence_pack(narrative_id)
    nti = get_nti_detail(narrative_id)

    if brief is None:
        # Synthesise a minimal brief from available data
        brief = {
            "narrative_title": narrative.get("title"),
            "narrative_description": narrative.get("description"),
            "risk_level": narrative.get("risk"),
            "key_findings": (evidence.get("evidence_samples") or [])[:5],
            "nti_score": nti.get("nti_score"),
            "nti_tier": nti.get("tier"),
            "actors": (evidence.get("actors") or [])[:10],
            "recommended_action": narrative.get("recommended_action"),
            "synthesised": True,
        }

    return {
        "narrative_id": narrative_id,
        "narrative": narrative,
        "brief": brief,
        "nti": nti,
        "version": brief.get("_version", 1),
        "generated_at": brief.get("_generated_at"),
    }


def get_nti_detail(narrative_id: int) -> Dict[str, Any]:
    """Return the latest NTI score for a narrative with full signal driver breakdown."""
    score = get_nti_score(str(narrative_id))
    if score is None:
        return {"narrative_id": narrative_id, "available": False, "drivers": [], "missing_signals": []}
    drivers = score.get("drivers") or []
    if isinstance(drivers, str):
        import json as _json
        try:
            drivers = _json.loads(drivers)
        except Exception:
            drivers = []
    return {
        "narrative_id": narrative_id,
        "available": True,
        "nti_score": score.get("nti_score"),
        "confidence": score.get("confidence"),
        "tier": score.get("tier"),
        "weight_set_name": score.get("weight_set_name"),
        "computed_at": score.get("computed_at"),
        "drivers": drivers,
        "missing_signals": score.get("missing_signals") or [],
    }


def get_narratives_list(limit: int = 50, offset: int = 0, risk_filter: str | None = None) -> Dict[str, Any]:
    frame, total = list_generated_narratives(limit=limit, offset=offset)
    narratives = [_decorate_narrative(record) for record in frame.fillna("").to_dict(orient="records")]
    if risk_filter:
        risk_upper = risk_filter.upper()
        narratives = [n for n in narratives if n.get("risk") == risk_upper]
    return {
        "workspace": "narratives",
        "total": total,
        "offset": offset,
        "limit": limit,
        "narratives": narratives,
    }


def get_narrative_workspace(narrative_id: int) -> Dict[str, Any]:
    narrative = _require_narrative(narrative_id)
    priority = get_priority_explanation(narrative_id)
    return {
        "narrative": narrative,
        "priority": priority,
        "context": {
            "selectedNarrativeId": narrative_id,
            "routes": {
                "investigate": f"/narratives/{narrative_id}/investigate",
                "respond": f"/narratives/{narrative_id}/respond",
                "measure": f"/narratives/{narrative_id}/measure",
            },
        },
        "trust": _narrative_trust(narrative, priority),
    }


def get_narrative_investigation(narrative_id: int) -> Dict[str, Any]:
    workspace = get_narrative_workspace(narrative_id)
    evidence_pack = build_evidence_pack(narrative_id)
    return {
        **workspace,
        "workspace": "investigate",
        "evidence_pack": evidence_pack,
        "case_history": get_narrative_case_history(narrative_id),
        "graph": get_narrative_graph(narrative_id),
        "map": get_narrative_map(narrative_id),
        "lifecycle": get_narrative_lifecycle_history(narrative_id),
    }


def get_narrative_respond(narrative_id: int) -> Dict[str, Any]:
    workspace = get_narrative_workspace(narrative_id)
    research_pack = build_research_pack(narrative_id)
    response_runs = list_response_runs(narrative_id, limit=10)
    approvals = [
        _normalize_approval_item(item)
        for item in get_pending_approvals(limit=50)
        if int(item.get("narrative_id") or 0) == narrative_id
    ]
    deployments = _narrative_deployments(narrative_id, limit=25)
    return {
        **workspace,
        "workspace": "respond",
        "research_pack": research_pack,
        "response_runs": response_runs,
        "approval_queue": approvals,
        "deployments": deployments,
        "response_learnings": get_narrative_response_learnings(narrative_id),
        "policy_state": {
            "human_review_required": True,
            "approval_visible": True,
            "audit_visible": True,
        },
    }


def get_narrative_outcomes(narrative_id: int) -> Dict[str, Any]:
    workspace = get_narrative_workspace(narrative_id)
    portfolio_effectiveness = get_effectiveness_summary()
    return {
        **workspace,
        "workspace": "measure",
        "deployments": _narrative_deployments(narrative_id, limit=25),
        "lifecycle": get_narrative_lifecycle_history(narrative_id),
        "portfolio_effectiveness": portfolio_effectiveness,
        "effectiveness_methodology": get_effectiveness_methodology(),
        "response_learnings": get_narrative_response_learnings(narrative_id),
        "recommendations": (build_research_pack(narrative_id).get("operator_guidance") or [])[:5],
    }


def get_narrative_graph(narrative_id: int) -> Dict[str, Any]:
    narrative = _require_narrative(narrative_id)
    evidence_pack = build_evidence_pack(narrative_id)
    actors = list(evidence_pack.get("actors") or [])
    label = narrative.get("parsed_label") or {}
    political_actors = list(label.get("political_actors") or [])
    risk_factors = list(label.get("risk_factors") or [])

    narrative_node_id = f"narrative:{narrative_id}"
    nodes = [
        {
            "id": narrative_node_id,
            "label": narrative["title"],
            "type": "narrative",
            "risk": narrative.get("risk"),
        }
    ]
    edges = []

    for actor in actors[:8]:
        actor_id = f"actor:{actor}"
        nodes.append({"id": actor_id, "label": str(actor), "type": "actor"})
        edges.append({"id": f"{narrative_node_id}->{actor_id}", "source": narrative_node_id, "target": actor_id, "relationship": "mentioned_in"})

    for actor in political_actors[:6]:
        actor_id = f"political:{actor}"
        nodes.append({"id": actor_id, "label": str(actor), "type": "political_actor"})
        edges.append({"id": f"{narrative_node_id}->{actor_id}", "source": narrative_node_id, "target": actor_id, "relationship": "attributed_to"})

    for factor in risk_factors[:5]:
        factor_id = f"risk:{factor}"
        nodes.append({"id": factor_id, "label": str(factor), "type": "risk_factor"})
        edges.append({"id": f"{narrative_node_id}->{factor_id}", "source": narrative_node_id, "target": factor_id, "relationship": "driven_by"})

    return {
        "narrative_id": narrative_id,
        "nodes": _dedupe_graph_nodes(nodes),
        "edges": edges,
        "summary": {
            "nodes": len(_dedupe_graph_nodes(nodes)),
            "edges": len(edges),
        },
    }


def get_narrative_map(narrative_id: int) -> Dict[str, Any]:
    narrative = _require_narrative(narrative_id)
    locations = list((narrative.get("parsed_label") or {}).get("locations") or [])
    return {
        "narrative_id": narrative_id,
        "mode": "secondary_geospatial",
        "locations": [
            {
                "id": f"location:{location}",
                "label": str(location),
                "type": "location",
                "geometry": None,
            }
            for location in locations
        ],
        "summary": {
            "location_count": len(locations),
            "geometry_available": False,
        },
    }


def get_narrative_case_history(narrative_id: int) -> Dict[str, Any]:
    return {
        "narrative_id": narrative_id,
        "annotations": list_annotations(narrative_id),
        "snapshots": list_snapshots(narrative_id),
    }


def get_system_summary() -> Dict[str, Any]:
    runtime = get_runtime_capabilities()
    trust = get_trust_scorecards()
    runs_frame, runs_total = get_recent_collector_runs(limit=12, offset=0)
    workers = get_worker_state()
    return {
        "workspace": "system",
        "tenant": _tenant_context(),
        "runtime_capabilities": runtime,
        "trust": trust,
        "collector_runs": {
            "summary": get_run_summary(),
            "items": runs_frame.fillna("").to_dict(orient="records"),
            "total": runs_total,
        },
        "workers": {
            "summary": get_worker_state_summary(),
            "items": workers.fillna("").to_dict(orient="records"),
        },
    }


def get_admin_tenant_summary() -> Dict[str, Any]:
    runtime = get_runtime_capabilities()
    trust = get_trust_scorecards()
    return {
        "workspace": "admin",
        "tenant": _tenant_context(),
        "role_modes": ROLE_MODES,
        "rbac": {
            "viewer_can_access": ["/command", "/system", "/narratives/:id/*"],
            "admin_required": ["/admin"],
        },
        "runtime": {
            "multi_tenant": runtime.get("multi_tenant", False),
            "database_backend": runtime.get("database_backend"),
            "queue_backend": runtime.get("queue_backend"),
        },
        "trust_summary": trust.get("summary", {}),
    }


def _require_narrative(narrative_id: int) -> Dict[str, Any]:
    record = get_generated_narrative(narrative_id)
    if not record:
        raise ValueError(f"Narrative {narrative_id} not found")
    decorated = _decorate_narrative(record)
    decorated["nti"] = get_latest_nti_score(narrative_id) or {}
    return decorated


def _decorate_narrative(record: Dict[str, Any]) -> Dict[str, Any]:
    parsed_label = _parse_label(record.get("label"))
    title = (
        str(record.get("narrative_title") or "").strip()
        or str(parsed_label.get("narrative_title") or "").strip()
        or f"Narrative {record.get('id')}"
    )
    description = (
        str(record.get("narrative_description") or "").strip()
        or str(parsed_label.get("narrative_description") or "").strip()
        or ""
    )
    confidence = None
    nti = get_latest_nti_score(int(record.get("id") or 0)) if record.get("id") else None
    if nti:
        confidence = nti.get("confidence")
    return {
        "id": int(record.get("id") or 0),
        "title": title,
        "label": title,
        "description": description,
        "risk": record.get("risk_level") or parsed_label.get("risk_level") or "LOW",
        "recommended_action": parsed_label.get("recommended_action"),
        "freshness": record.get("created_at"),
        "confidence": confidence,
        "velocity": record.get("velocity"),
        "posts": list(record.get("posts_json") or []),
        "actors": list(record.get("actors_json") or []),
        "created_at": record.get("created_at"),
        "parsed_label": parsed_label,
        "raw": record,
    }


def _parse_label(label_raw: Any) -> Dict[str, Any]:
    if isinstance(label_raw, dict):
        return label_raw
    if label_raw in (None, ""):
        return {}
    try:
        return parse_label(str(label_raw))
    except Exception:
        return {}


def _normalize_approval_item(item: Dict[str, Any]) -> Dict[str, Any]:
    parsed_label = _parse_label(item.get("narrative_label"))
    preview = evaluate_approval_rules(
        {
            **item,
            "id": item.get("format_id"),
            "approval_status": item.get("approval_status"),
            "risk_level": item.get("risk_level"),
        },
        action="approve",
        analyst_id="analyst",
        note="",
        record_audit=False,
    )
    return {
        "format_id": item.get("format_id"),
        "narrative_id": item.get("narrative_id"),
        "narrative_title": parsed_label.get("narrative_title") or f"Narrative {item.get('narrative_id')}",
        "format_type": item.get("format_type"),
        "approval_status": item.get("approval_status"),
        "risk": item.get("risk_level"),
        "quality_score": item.get("quality_score"),
        "factual_review_status": item.get("factual_review_status"),
        "latest_reviewer": item.get("latest_reviewer"),
        "latest_review_action": item.get("latest_review_action"),
        "created_at": item.get("created_at"),
        "policy_preview": preview,
        "approval_blocked": not preview.get("allow", True),
        "blocking_rule_ids": [rule.get("id") for rule in preview.get("failed_rules", [])],
        "warning_rule_ids": [rule.get("id") for rule in preview.get("warnings", [])],
    }


def _narrative_deployments(narrative_id: int, limit: int = 25) -> List[Dict[str, Any]]:
    frame, _ = list_response_deployments(limit=max(limit, 50), offset=0)
    if frame.empty or "narrative_id" not in frame.columns:
        return []
    filtered = frame[frame["narrative_id"] == narrative_id].head(limit)
    return filtered.fillna("").to_dict(orient="records")


def _tenant_context() -> Dict[str, Any]:
    return {
        "tenant_id": get_tenant_id(),
        "multi_tenant": is_multi_tenant_enabled(),
        "role_modes": ROLE_MODES,
    }


def _overall_status(scorecards: List[Dict[str, Any]]) -> str:
    statuses = {str(item.get("status") or "").lower() for item in scorecards}
    if "blocked" in statuses:
        return "blocked"
    if "degraded" in statuses:
        return "degraded"
    return "healthy"


def _why_it_matters(narrative: Dict[str, Any], priority: Dict[str, Any]) -> str:
    drivers = list(priority.get("drivers") or [])
    if drivers:
        return f"Priority drivers: {', '.join(str(driver) for driver in drivers[:3])}"
    risk_factors = list((narrative.get("parsed_label") or {}).get("risk_factors") or [])
    if risk_factors:
        return f"Risk factors: {', '.join(risk_factors[:3])}"
    return "This narrative is prioritized for analyst attention based on current risk and freshness."


def _narrative_trust(narrative: Dict[str, Any], priority: Dict[str, Any]) -> Dict[str, Any]:
    nti = narrative.get("nti") or {}
    return {
        "freshness": narrative.get("freshness"),
        "confidence": nti.get("confidence"),
        "explanation_available": bool(priority),
        "provenance_available": True,
    }


def _dedupe_graph_nodes(nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = {}
    for node in nodes:
        seen[str(node.get("id"))] = node
    return list(seen.values())
