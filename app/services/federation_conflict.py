"""Federation Conflict Resolution Engine.

When signals arrive from multiple federation peers for the same entity,
this engine determines which value to accept using the doctrine-defined rules:

    NTI_SCORE            — higher score wins (most severe threat takes precedence)
    NARRATIVE_FINGERPRINT — higher confidence wins (more certain detection wins)
    ACTOR_RISK            — recency wins (most recent assessment is authoritative)

All resolution decisions are logged for auditability.

CA Architecture Decision 2.5.5 (Phase 5C):
    "Conflict resolution: higher score wins for threat signals,
     recency wins for actor risk."
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.services.logger import get_logger

logger = get_logger("federation_conflict")

SIGNAL_NTI_SCORE             = "NTI_SCORE"
SIGNAL_ACTOR_RISK            = "ACTOR_RISK"
SIGNAL_NARRATIVE_FINGERPRINT = "NARRATIVE_FINGERPRINT"


@dataclass
class SignalCandidate:
    """Represents a signal value from a federation peer."""
    peer_node_id: str
    signal_type:  str
    score:        float
    confidence:   float
    timestamp:    str          # ISO-8601
    metadata:     dict[str, Any]


@dataclass
class ResolutionResult:
    winner:       SignalCandidate
    loser:        SignalCandidate | None
    rule_applied: str
    merged_metadata: dict[str, Any]


def _parse_ts(ts: str) -> datetime:
    try:
        dt = datetime.fromisoformat(ts)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


# ── Per-type resolvers ────────────────────────────────────────────────────────

def _resolve_nti_score(local: SignalCandidate, incoming: SignalCandidate) -> ResolutionResult:
    """Higher score wins. Tie-break: higher confidence."""
    if incoming.score > local.score:
        winner, loser, rule = incoming, local, "higher-score-wins"
    elif incoming.score == local.score and incoming.confidence > local.confidence:
        winner, loser, rule = incoming, local, "tie-break-higher-confidence"
    else:
        winner, loser, rule = local, incoming, "local-score-dominant"

    merged = {**local.metadata, **winner.metadata}
    return ResolutionResult(winner=winner, loser=loser, rule_applied=rule, merged_metadata=merged)


def _resolve_actor_risk(local: SignalCandidate, incoming: SignalCandidate) -> ResolutionResult:
    """Recency wins — most recent assessment is authoritative."""
    local_ts    = _parse_ts(local.timestamp)
    incoming_ts = _parse_ts(incoming.timestamp)

    if incoming_ts > local_ts:
        winner, loser, rule = incoming, local, "recency-wins"
    elif incoming_ts == local_ts and incoming.confidence > local.confidence:
        winner, loser, rule = incoming, local, "tie-break-higher-confidence"
    else:
        winner, loser, rule = local, incoming, "local-more-recent"

    # Merge metadata: incoming overrides on conflict (most recent owns the namespace)
    merged = {**local.metadata, **incoming.metadata} if winner is incoming else {**incoming.metadata, **local.metadata}
    return ResolutionResult(winner=winner, loser=loser, rule_applied=rule, merged_metadata=merged)


def _resolve_narrative_fingerprint(local: SignalCandidate, incoming: SignalCandidate) -> ResolutionResult:
    """Higher confidence wins — more certain detection takes precedence."""
    if incoming.confidence > local.confidence:
        winner, loser, rule = incoming, local, "higher-confidence-wins"
    elif incoming.confidence == local.confidence and incoming.score > local.score:
        winner, loser, rule = incoming, local, "tie-break-higher-score"
    else:
        winner, loser, rule = local, incoming, "local-confidence-dominant"

    merged = {**local.metadata, **winner.metadata}
    return ResolutionResult(winner=winner, loser=loser, rule_applied=rule, merged_metadata=merged)


_RESOLVERS = {
    SIGNAL_NTI_SCORE:             _resolve_nti_score,
    SIGNAL_ACTOR_RISK:            _resolve_actor_risk,
    SIGNAL_NARRATIVE_FINGERPRINT: _resolve_narrative_fingerprint,
}


# ── Public API ────────────────────────────────────────────────────────────────

def resolve_signal(
    signal_type: str,
    local: SignalCandidate,
    incoming: SignalCandidate,
) -> ResolutionResult:
    """Resolve a conflict between a local signal value and an incoming federated one.

    Returns a ResolutionResult indicating which candidate wins and which rule applied.
    The caller decides whether to update local state based on result.winner.
    """
    resolver = _RESOLVERS.get(signal_type)
    if not resolver:
        # Unknown type: local always wins (safety default)
        logger.warning("No resolver for signal_type=%s — local wins by default", signal_type)
        return ResolutionResult(
            winner=local, loser=incoming,
            rule_applied="unknown-type-local-default",
            merged_metadata=local.metadata,
        )

    result = resolver(local, incoming)
    logger.debug(
        "Conflict resolved: type=%s rule=%s winner_peer=%s",
        signal_type, result.rule_applied,
        result.winner.peer_node_id[:16],
    )
    return result


def should_accept_incoming(
    signal_type: str,
    incoming: SignalCandidate,
    local: SignalCandidate | None,
) -> tuple[bool, str]:
    """Convenience: determine if an incoming signal should be accepted.

    If no local value exists, always accept. Otherwise resolve the conflict.
    Returns (accept: bool, rule: str).
    """
    if local is None:
        return True, "no-local-value"

    result = resolve_signal(signal_type, local, incoming)
    accepted = result.winner is incoming
    return accepted, result.rule_applied
