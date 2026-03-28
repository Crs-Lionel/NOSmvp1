"""Narrative intelligence pipeline.

Upgrades (M1):
  - Uses parse_label() to extract structured risk from LLM JSON
  - CIB score factored into final risk level escalation
  - Source reliability tiers passed to labeler as context
  - merge_duplicate_events() replaces remove_duplicate_texts() for richer dedup
  - risk_factors and recommended_action preserved in narrative record

Upgrades (M2 — MANIPULATE):
  - Actor registry: persistent actor identity + cross-platform dedup + risk scoring
  - Narrative lifecycle: EMERGING → GROWING → PEAK → DECLINING → DORMANT
  - CIB temporal persistence: checks actor recurrence across pipeline runs
  - Analyst brief: auto-generated after each cluster and stored to DB
"""

import json
from typing import Dict, List

from app.ontology.pipeline_writer import write_cluster_to_ontology
from app.storage.lineage_repository import record_lineage, OP_CLUSTER, OP_SCORE, OP_GENERATE, OP_DEPLOY, OP_LABEL
from app.intelligence.narrative_clustering import cluster_narratives
from app.intelligence.narrative_labeler import label_cluster, parse_label
from app.intelligence.nti import score_narrative, persist_nti_score
from app.intelligence.narrative_campaigns import attribute_to_campaign
from app.intelligence.narrative_actor_graph import summarize_actor_network
from app.response.counter_narrative import generate_response
from app.deployment.deploy_responses import deploy_response
from app.intelligence.narrative_memory import get_hours_since_last_activity, update_narrative_memory
from app.intelligence.narrative_velocity import detect_velocity
from app.intelligence.narrative_fingerprint import generate_fingerprint
from app.processors.deduplicate import merge_duplicate_events
from app.intelligence.actor_detector import detect_actors
from app.intelligence.actor_registry import upsert_actors
from app.intelligence.narrative_lifecycle import advance_lifecycle
from app.intelligence.analyst_brief import generate_brief
from app.response.content_generator import generate_all_formats
from app.services.trajectory_tracker import record_snapshot
from app.services.logger import get_logger
from app.storage.narrative_repository import get_activity_texts, get_activity_frame
from app.storage.narrative_ops_repository import (
    create_narrative_record,
    create_response_record,
)

logger = get_logger("narrative_pipeline")


def _get_source_tiers(texts: List[str]) -> dict:
    """Return {source: reliability_tier} for sources active in current activity frame."""
    try:
        from app.services.source_reliability import get_all_reliability
        all_rel = get_all_reliability(limit=50)
        return {r["source"]: r["reliability_tier"] for r in all_rel}
    except Exception:
        return {}


def _get_cluster_cib(posts: List[str]) -> tuple:
    """Return (cib_score, cib_signals) for a cluster of texts."""
    try:
        from app.intelligence.cib_detector import score_events_for_cib
        # Wrap texts as minimal event dicts
        fake_events = [
            {"event_id": str(i), "platform": "unknown", "source": "pipeline",
             "title": "", "content": t, "created_at": None}
            for i, t in enumerate(posts)
        ]
        scored = score_events_for_cib(fake_events)
        if not scored:
            return None, None
        # Return highest CIB score in the cluster
        top = max(scored, key=lambda x: x[1])
        return top[1], top[2]
    except Exception:
        return None, None


def _escalate_risk(label_risk: str, cib_score: float | None, source_tiers: dict) -> str:
    """Escalate risk level based on CIB score and source reliability."""
    risk_order = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    level = label_risk.upper() if label_risk.upper() in risk_order else "LOW"
    idx = risk_order.index(level)

    # CIB escalation
    if cib_score is not None:
        if cib_score >= 0.6 and idx < 2:
            idx = 2   # at least HIGH
            logger.info("Risk escalated to HIGH due to CIB score %.2f", cib_score)
        elif cib_score >= 0.3 and idx < 1:
            idx = 1   # at least MEDIUM
            logger.info("Risk escalated to MEDIUM due to CIB score %.2f", cib_score)

    # Low-reliability source dominant → keep or bump
    low_rel_sources = [s for s, t in source_tiers.items() if t == "LOW"]
    if len(low_rel_sources) >= 3 and idx < 1:
        idx = 1
        logger.info("Risk escalated to MEDIUM — %d low-reliability sources", len(low_rel_sources))

    return risk_order[idx]


def _build_activity_lookup(activity_df) -> Dict[str, List[dict]]:
    lookup: Dict[str, List[dict]] = {}
    if activity_df is None or getattr(activity_df, "empty", True):
        return lookup
    for _, row in activity_df.iterrows():
        record = dict(row)
        text = _activity_text(record)
        if not text:
            continue
        lookup.setdefault(text, []).append(record)
    return lookup


def _activity_text(record: dict) -> str:
    title = str(record.get("title") or "").strip()
    content = str(record.get("content") or "").strip()
    return " ".join(part for part in [title, content] if part).strip()


def _match_cluster_events(posts: List[str], activity_lookup: Dict[str, List[dict]] | None) -> List[dict]:
    if not activity_lookup:
        return []
    matched: List[dict] = []
    seen: set[tuple[str, str]] = set()
    for post in posts:
        key = str(post or "").strip()
        if not key:
            continue
        for record in activity_lookup.get(key, []):
            dedup_key = (
                str(record.get("storage_table") or "raw_event"),
                str(record.get("record_id") or record.get("event_id") or ""),
            )
            if dedup_key in seen or not dedup_key[1]:
                continue
            seen.add(dedup_key)
            matched.append(record)
    return matched


def run_narrative_pipeline():
    texts = get_activity_texts(limit=150)
    activity_df, _ = get_activity_frame(limit=300)
    activity_lookup = _build_activity_lookup(activity_df)
    clusters = cluster_narratives(texts)
    source_tiers = _get_source_tiers(texts)
    velocity = detect_velocity()

    processed = 0
    failed = 0

    for cluster_id, posts in clusters.items():
        logger.info("Processing cluster %s (%d posts)", cluster_id, len(posts))
        try:
            _process_cluster(cluster_id, posts, source_tiers, velocity, activity_lookup=activity_lookup)
            processed += 1
        except Exception as exc:
            failed += 1
            logger.error(
                "Cluster %s processing failed — skipping (processed=%d failed=%d): %s",
                cluster_id, processed, failed, exc,
                exc_info=True,
            )

    logger.info(
        "Narrative pipeline complete: processed=%d failed=%d total=%d",
        processed, failed, len(clusters),
    )


def _process_cluster(cluster_id, posts, source_tiers, velocity, *, activity_lookup: Dict[str, List[dict]] | None = None):
    """Process a single narrative cluster — isolated so failures don't crash the pipeline."""
    # Semantic dedup — merge near-duplicates, preserve source lineage
    post_events = [{"content": p, "title": "", "source": "pipeline", "event_id": str(i)} for i, p in enumerate(posts)]
    merged = merge_duplicate_events(post_events)
    posts = [e.get("content") or e.get("title", "") for e in merged if e.get("content") or e.get("title")]
    if not posts:
        return

    # CIB analysis on this cluster
    cib_score, cib_signals = _get_cluster_cib(posts)
    if cib_score and cib_score >= 0.3:
        logger.warning(
            "Cluster %s CIB score: %.2f — signals: %s",
            cluster_id, cib_score, cib_signals,
        )

    # LLM label with full context injection
    label_raw = label_cluster(
        posts,
        cib_score=cib_score,
        cib_signals=cib_signals,
        source_tiers=source_tiers,
    )
    parsed = parse_label(label_raw)

    logger.info("Cluster %s label: %s", cluster_id, parsed.get("narrative_title"))

    # Risk: combine LLM judgment + CIB + source reliability
    base_risk = parsed.get("risk_level", "LOW")
    risk = _escalate_risk(base_risk, cib_score, source_tiers)

    actors = detect_actors(label_raw)
    logger.info("Cluster %s actors: %s", cluster_id, actors)

    # Fingerprint must be computed BEFORE campaign attribution and NTI decay
    fingerprint = generate_fingerprint(posts)

    # Recency: how long since this narrative was last active (for NTI decay)
    hours_since_active = get_hours_since_last_activity(fingerprint)

    # NTI: compute Narrative Threat Index — fully behavioral, no external index
    try:
        from app.services.nti_calibration import get_active_weights
        from app.intelligence.actor_registry import get_actors_by_names
        weights, weight_set_name = get_active_weights()

        # Collect behavioral actor registry scores for matched actors in this cluster
        actor_registry_scores = get_actors_by_names(actors) if actors else None

        nti_result = score_narrative(
            narrative_id=str(cluster_id),
            cib_score=cib_score,
            velocity_multiplier=velocity,
            source_tiers=source_tiers,
            actor_registry_scores=actor_registry_scores or None,
            platform_count=len(set(
                p.split("|")[0] for p in posts if "|" in p
            )) or None,
            hours_since_last_activity=hours_since_active,
            weights=weights,
            weight_set_name=weight_set_name,
        )

        # NTI tier can escalate final risk level — takes the higher of the two
        _tier_to_risk = {"LOW": "LOW", "MEDIUM": "MEDIUM", "HIGH": "HIGH", "CRITICAL": "CRITICAL"}
        _risk_ord = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
        nti_risk = _tier_to_risk.get(nti_result.tier, "LOW")
        if _risk_ord.index(nti_risk) > _risk_ord.index(risk):
            logger.info(
                "Cluster %s risk escalated %s→%s by NTI (score=%.1f tier=%s)",
                cluster_id, risk, nti_risk, nti_result.nti, nti_result.tier,
            )
            risk = nti_risk

    except Exception as _nti_exc:
        nti_result = None
        logger.debug("NTI scoring skipped for cluster %s: %s", cluster_id, _nti_exc)

    # Campaign attribution — is this narrative part of a recurring campaign?
    campaign_attribution = None
    try:
        from app.intelligence.campaign_tracker import load_recent_narrative_records
        recent = load_recent_narrative_records(days_back=30)
        if recent:
            campaign_attribution = attribute_to_campaign(
                fingerprint=fingerprint,
                actors=actors,
                recent_narratives=recent,
            )
            if campaign_attribution:
                logger.warning("CAMPAIGN MATCH cluster %s: %s", cluster_id, campaign_attribution)
    except Exception as _camp_exc:
        logger.debug("Campaign attribution skipped: %s", _camp_exc)

    # Actor network summary for this cluster
    try:
        actor_network = summarize_actor_network([actors]) if actors else {}
        if actor_network.get("top_actors"):
            logger.info(
                "Cluster %s top actors: %s",
                cluster_id,
                [a["actor"] for a in actor_network["top_actors"][:3]],
            )
    except Exception:
        actor_network = {}

    # Counter-narrative — pass platform context from cluster sources
    response = generate_response(label_raw, posts)

    narrative_id = create_narrative_record(
        label=label_raw,
        posts=posts,
        actors=actors,
        risk_level=risk,
        velocity=velocity,
    )
    record_lineage(
        source_type="cluster",
        source_id=str(cluster_id),
        target_type="narrative",
        target_id=str(narrative_id),
        operation=OP_CLUSTER,
        metadata={"risk": risk, "post_count": len(posts)},
    )
    record_lineage(
        source_type="cluster",
        source_id=str(cluster_id),
        target_type="narrative",
        target_id=str(narrative_id),
        operation=OP_LABEL,
        metadata={
            "narrative_title": parsed.get("narrative_title"),
            "base_risk": base_risk,
            "final_risk": risk,
            "recommended_action": parsed.get("recommended_action"),
            "coordinated": parsed.get("coordinated"),
        },
    )
    for matched_event in _match_cluster_events(posts, activity_lookup):
        record_lineage(
            source_type=str(matched_event.get("storage_table") or "raw_event"),
            source_id=str(matched_event.get("record_id") or matched_event.get("event_id") or ""),
            target_type="narrative",
            target_id=str(narrative_id),
            operation=OP_CLUSTER,
            metadata={
                "source": matched_event.get("source"),
                "platform": matched_event.get("platform"),
                "created_at": matched_event.get("created_at"),
            },
        )
    if nti_result is not None:
        record_lineage(
            source_type="narrative",
            source_id=str(narrative_id),
            target_type="nti_score",
            target_id=str(narrative_id),
            operation=OP_SCORE,
            metadata={"nti": nti_result.nti, "tier": nti_result.tier},
        )

    response_id = create_response_record(
        narrative_id=narrative_id,
        response_text=response,
        status="generated",
    )
    record_lineage(
        source_type="narrative",
        source_id=str(narrative_id),
        target_type="response",
        target_id=str(response_id),
        operation=OP_GENERATE,
    )

    deploy_response(label_raw, response, narrative_id=narrative_id, response_id=response_id)
    record_lineage(
        source_type="response",
        source_id=str(response_id),
        target_type="deployment",
        target_id=str(narrative_id),
        operation=OP_DEPLOY,
        metadata={"channel": "logfile"},
    )

    # ── M4: Trajectory — record pre_deploy baseline snapshot ─────────────────
    try:
        record_snapshot(
            narrative_id=narrative_id,
            snapshot_type="pre_deploy",
            nti_score=nti_result.nti if nti_result else None,
            nti_tier=nti_result.tier if nti_result else None,
            velocity=velocity,
            post_count=len(posts),
            lifecycle_state=lifecycle_state if "lifecycle_state" in dir() else None,
        )
    except Exception as _traj_exc:
        logger.debug("Trajectory pre_deploy snapshot skipped: %s", _traj_exc)

    # ── M3: Multi-format content generation — all 7 formats → approval queue ─
    try:
        formats = generate_all_formats(
            narrative_id=narrative_id,
            label_raw=label_raw,
            posts=posts,
            risk_level=risk,
            response_id=response_id,
        )
        if formats:
            logger.info(
                "Cluster %s: %d content formats generated → approval queue",
                cluster_id, len(formats),
            )
        # CRITICAL/HIGH narratives get flagged for priority review
        if risk in ("CRITICAL", "HIGH"):
            logger.warning(
                "PRIORITY REVIEW: Cluster %s (%s) — %d formats awaiting analyst approval",
                cluster_id, risk, len(formats),
            )
    except Exception as _fmt_exc:
        logger.debug("Multi-format generation skipped for cluster %s: %s", cluster_id, _fmt_exc)

    # Persist NTI score for audit and replay
    if nti_result is not None:
        persist_nti_score(str(narrative_id), nti_result)

    # Record pre-deployment velocity for effectiveness tracking
    try:
        from app.services.response_effectiveness import record_pre_deployment_velocity
        record_pre_deployment_velocity(response_id, velocity)
    except Exception:
        pass

    update_narrative_memory(fingerprint, label_raw, risk, velocity, len(posts))

    # ── M2: Actor Registry — persist actor identities + narrative links ───────
    try:
        upsert_actors(
            raw_names=actors,
            narrative_id=narrative_id,
            narrative_risk=risk,
            cib_flagged=(cib_score is not None and cib_score >= 0.3),
        )
        logger.debug("Cluster %s actors upserted to registry", cluster_id)
    except Exception as _actor_exc:
        logger.debug("Actor registry upsert skipped for cluster %s: %s", cluster_id, _actor_exc)

    # ── M2: Narrative Lifecycle — advance state machine ───────────────────────
    try:
        lifecycle_state = advance_lifecycle(
            narrative_id=narrative_id,
            velocity=velocity,
            post_count=len(posts),
            hours_since_active=hours_since_active,
            nti_score=nti_result.nti if nti_result else None,
        )
        logger.debug("Cluster %s lifecycle: %s", cluster_id, lifecycle_state)
    except Exception as _lc_exc:
        logger.debug("Lifecycle advance skipped for cluster %s: %s", cluster_id, _lc_exc)

    # ── M2: CIB Temporal Persistence — enhance CIB score if actor is recurring ─
    try:
        from app.intelligence.cib_detector import score_fingerprint_cib
        from app.intelligence.actor_registry import _canonical
        canonical_actors = [_canonical(a) for a in actors if a]
        enhanced_cib, enhanced_signals = score_fingerprint_cib(
            fingerprint=fingerprint,
            actors=canonical_actors,
            base_cib_score=cib_score or 0.0,
            base_signals=cib_signals or [],
        )
        if enhanced_cib != (cib_score or 0.0):
            logger.warning(
                "Cluster %s CIB temporal persistence detected — score %.2f→%.2f",
                cluster_id, cib_score or 0.0, enhanced_cib,
            )
    except Exception as _tcib_exc:
        logger.debug("CIB temporal persistence check skipped: %s", _tcib_exc)

    # ── M2: Analyst Brief — generate and persist ──────────────────────────────
    try:
        brief = generate_brief(narrative_id)
        if brief:
            logger.info(
                "Cluster %s analyst brief generated (v%d risk=%s lifecycle=%s)",
                cluster_id, brief.get("version", 1), risk,
                brief.get("headline", {}).get("lifecycle_state", "?"),
            )
    except Exception as _brief_exc:
        logger.debug("Analyst brief generation skipped for cluster %s: %s", cluster_id, _brief_exc)

    # Write to ontology — persistent typed objects with provenance
    try:
        from app.storage.db_provider import connect, return_connection
        _ont_conn = connect()
        try:
            with _ont_conn.cursor() as _ont_cur:
                _platforms = list({e.get("platform", "unknown") for e in posts if isinstance(e, dict)})
                _campaign_id = None
                if campaign_attribution:
                    import re as _re
                    _m = _re.search(r"Campaign ([A-Fa-f0-9]{8})", campaign_attribution)
                    if _m:
                        _campaign_id = _m.group(1)
                write_cluster_to_ontology(
                    _ont_cur,
                    fingerprint=fingerprint,
                    label=parsed.get("narrative_title"),
                    risk_level=risk,
                    nti_score=nti_result.nti if nti_result else None,
                    campaign_id=_campaign_id,
                    raw_actors=actors,
                    platforms=_platforms,
                    post_count=len(posts),
                    cib_score=cib_score,
                    metadata={
                        "psychological_vectors": parsed.get("psychological_vectors") or [],
                        "locations": parsed.get("locations") or [],
                        "sentiment": parsed.get("sentiment"),
                        "recommended_action": parsed.get("recommended_action"),
                    },
                    raw_posts=posts if isinstance(posts, list) else None,
                )
            _ont_conn.commit()
        finally:
            return_connection(_ont_conn)
    except Exception as _ont_exc:
        logger.debug("Ontology write skipped for cluster %s: %s", cluster_id, _ont_exc)

    logger.info(
        "Cluster %s done — risk=%s nti=%.1f cib=%.2f velocity=%.2f",
        cluster_id, risk,
        nti_result.nti if nti_result else 0.0,
        cib_score or 0.0,
        velocity,
    )
