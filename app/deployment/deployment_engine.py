"""Deployment Engine — Palantir-grade counter-narrative deployment orchestrator.

Responsibilities:
  1. Channel registry    — load and validate all configured channel adapters
  2. Approval gate       — only deploy APPROVED content (enforced, not optional)
  3. Multi-channel fan-out — dispatch to all eligible channels in parallel
  4. Retry with backoff  — transient failures are retried up to MAX_RETRIES times
  5. Dead letter queue   — permanent failures written to dead_letter_events
  6. Audit trail         — every deploy attempt recorded in response_deployments
  7. Rate limiting       — respect per-channel RPM limits

Deployment flow:
    deploy(narrative_id, format_ids=None)
      → validate approval status
      → fan out to [logfile, webhook?, twitter?, reddit?]
      → retry failed channels
      → write audit records
      → return DeploymentSummary

Usage:
    engine = DeploymentEngine()
    summary = engine.deploy(narrative_id=42)
    print(summary.successful_channels)
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Type

from app.deployment.channels.base import ChannelAdapter, PublishResult
from app.storage.audit_repository import record_audit_event
from app.deployment.channels.logfile import LogfileChannel
from app.services.channel_fit import get_channel_fit
from app.services.policy_engine import evaluate_deployment_gate
from app.deployment.channels.webhook import WebhookChannel
from app.deployment.channels.twitter import TwitterChannel
from app.deployment.channels.reddit import RedditChannel
from app.services.logger import get_logger
from app.services.response_catalog import get_response_catalog, get_strategy_template
from app.services.tenant_context import get_tenant_id
from app.storage.db_provider import connect, return_connection
from app.storage.lineage_repository import OP_DEPLOY, record_lineage

logger = get_logger("deployment_engine")

MAX_RETRIES     = 3
RETRY_BASE_SECS = 1.0   # exponential backoff base
DLQ_QUEUE_NAME  = "deployment"


# ── Result types ──────────────────────────────────────────────────────────────

@dataclass
class ChannelDeployResult:
    channel:       str
    format_type:   str
    success:       bool
    post_url:      Optional[str]  = None
    error_message: Optional[str]  = None
    attempts:      int            = 1
    idempotency_key: Optional[str] = None
    metadata:      Dict[str, Any] = field(default_factory=dict)


@dataclass
class DeploymentSummary:
    narrative_id:       int
    formats_attempted:  int
    successful_channels: List[str] = field(default_factory=list)
    failed_channels:     List[str] = field(default_factory=list)
    results:             List[ChannelDeployResult] = field(default_factory=list)
    deployed_at:         str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def success_count(self) -> int:
        return len(self.successful_channels)

    @property
    def fully_successful(self) -> bool:
        return len(self.failed_channels) == 0 and self.success_count > 0


# ── Engine ────────────────────────────────────────────────────────────────────

class DeploymentEngine:
    """Orchestrates multi-channel counter-narrative deployment.

    Instantiate once and call `deploy()` for each narrative.
    """

    _CHANNEL_CLASSES: List[Type[ChannelAdapter]] = [
        LogfileChannel,
        WebhookChannel,
        TwitterChannel,
        RedditChannel,
    ]

    def __init__(self) -> None:
        # Instantiate and register all available channels
        self._channels: List[ChannelAdapter] = []
        for cls in self._CHANNEL_CLASSES:
            try:
                adapter = cls()
                self._channels.append(adapter)
                if adapter.can_publish():
                    logger.info("Channel registered: %s (%s)", adapter.channel_id, adapter.channel_name)
                else:
                    logger.debug("Channel unavailable (no creds): %s", adapter.channel_id)
            except Exception as exc:
                logger.warning("Channel init failed %s: %s", cls.__name__, exc)

    def available_channels(self) -> List[str]:
        """Return IDs of channels that are currently configured and ready."""
        return [c.channel_id for c in self._channels if c.can_publish()]

    def preflight(
        self,
        narrative_id: int,
        format_ids: Optional[List[int]] = None,
        channel_filter: Optional[List[str]] = None,
        skip_approval_check: bool = False,
        strategy_id: str = "rebuttal",
    ) -> Dict[str, Any]:
        """Return deployment readiness before attempting publish."""
        formats = self._load_approved_formats(narrative_id, format_ids, skip_approval_check)
        selected_channels = [
            channel for channel in self._channels
            if channel_filter is None or channel.channel_id in channel_filter
        ]
        channel_checks = []
        ready_channels = []
        blocked_channels = []
        for channel in selected_channels:
            ready = channel.can_publish()
            check = {
                "channel_id": channel.channel_id,
                "channel_name": channel.channel_name,
                "ready": ready,
                "rate_limit_rpm": channel.rate_limit_rpm,
            }
            channel_checks.append(check)
            if ready:
                ready_channels.append(channel.channel_id)
            else:
                blocked_channels.append(channel.channel_id)

        blockers = []
        if not formats:
            blockers.append("No approved formats available for deployment")
        if not ready_channels:
            blockers.append("No deployment channels are currently ready")
        policy_checks = self._evaluate_deployment_policy(formats)
        for check in policy_checks:
            if not check["allow"]:
                blockers.append(f"Policy blocked format {check['format_id']}: {check['reason']}")

        return {
            "narrative_id": narrative_id,
            "formats_ready": len(formats),
            "format_ids": [fmt["id"] for fmt in formats],
            "format_types": sorted({fmt.get("format_type", "default") for fmt in formats}),
            "strategy_template": {
                "strategy_id": strategy_id,
                **get_strategy_template(strategy_id),
            },
            "response_catalog_summary": get_response_catalog()["summary"],
            "channel_fit": [
                get_channel_fit(
                    fmt.get("format_type", "default"),
                    available_channels=ready_channels,
                )
                for fmt in formats
            ],
            "policy_checks": policy_checks,
            "selected_channels": [check["channel_id"] for check in channel_checks],
            "ready_channels": ready_channels,
            "blocked_channels": blocked_channels,
            "channel_checks": channel_checks,
            "blockers": blockers,
            "ready": len(blockers) == 0,
            "skip_approval_check": skip_approval_check,
        }

    def deploy(
        self,
        narrative_id: int,
        format_ids: Optional[List[int]] = None,
        channel_filter: Optional[List[str]] = None,
        skip_approval_check: bool = False,
    ) -> DeploymentSummary:
        """Deploy approved content for a narrative to all configured channels.

        Args:
            narrative_id:        The narrative to deploy counter-content for.
            format_ids:          If set, only deploy these specific content_formats IDs.
                                 If None, deploy all APPROVED formats for this narrative.
            channel_filter:      If set, only deploy to these channel IDs.
            skip_approval_check: DANGEROUS — bypass approval gate (internal/test use only).

        Returns:
            DeploymentSummary with per-channel results.
        """
        summary = DeploymentSummary(narrative_id=narrative_id, formats_attempted=0)

        # ── 1. Load approved formats ──────────────────────────────────────────
        formats = self._load_approved_formats(narrative_id, format_ids, skip_approval_check)
        if not formats:
            logger.info(
                "DeploymentEngine: no approved formats for narrative %d — nothing to deploy",
                narrative_id,
            )
            return summary
        policy_checks = self._evaluate_deployment_policy(formats)
        denied_checks = [check for check in policy_checks if not check["allow"]]
        if denied_checks:
            logger.warning(
                "DeploymentEngine: narrative=%d blocked by policy: %s",
                narrative_id,
                denied_checks,
            )
            return summary

        # ── 2. Resolve active channels ────────────────────────────────────────
        active_channels = [
            c for c in self._channels
            if c.can_publish()
            and (channel_filter is None or c.channel_id in channel_filter)
        ]
        if not active_channels:
            logger.warning("DeploymentEngine: no active channels — deploying to logfile only")
            active_channels = [LogfileChannel()]

        logger.info(
            "DeploymentEngine: narrative=%d formats=%d channels=%s",
            narrative_id, len(formats), [c.channel_id for c in active_channels],
        )

        # ── 3. Fan out ────────────────────────────────────────────────────────
        for fmt in formats:
            summary.formats_attempted += 1
            fmt_id       = fmt["id"]
            content      = fmt.get("content", "")
            format_type  = fmt.get("format_type", "default")

            for channel in active_channels:
                idempotency_key = self._compute_idempotency_key(
                    narrative_id=narrative_id,
                    format_id=fmt_id,
                    channel=channel.channel_id,
                )
                existing = self._load_existing_deployment(idempotency_key)
                if existing:
                    result = ChannelDeployResult(
                        channel=channel.channel_id,
                        format_type=format_type,
                        success=existing["deployment_status"] == "sent",
                        post_url=existing.get("post_url"),
                        error_message=existing.get("error_message"),
                        attempts=(existing.get("retry_count") or 0) + 1,
                        idempotency_key=idempotency_key,
                        metadata={"idempotent_replay": True},
                    )
                else:
                    result = self._deploy_with_retry(
                        channel=channel,
                        content=content,
                        format_type=format_type,
                        narrative_id=narrative_id,
                        idempotency_key=idempotency_key,
                    )

                    self._record_deployment(
                        narrative_id=narrative_id,
                        format_id=fmt_id,
                        response_id=fmt.get("response_id", 0),
                        channel=channel.channel_id,
                        result=result,
                    )

                summary.results.append(result)
                if result.success:
                    if channel.channel_id not in summary.successful_channels:
                        summary.successful_channels.append(channel.channel_id)
                else:
                    if channel.channel_id not in summary.failed_channels:
                        summary.failed_channels.append(channel.channel_id)
                    self._send_to_dlq(narrative_id, fmt_id, channel.channel_id, result.error_message)

        logger.info(
            "DeploymentEngine: narrative=%d done — success=%d failed=%d",
            narrative_id, len(summary.successful_channels), len(summary.failed_channels),
        )
        return summary

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _deploy_with_retry(
        self,
        channel: ChannelAdapter,
        content: str,
        format_type: str,
        narrative_id: int,
        idempotency_key: Optional[str] = None,
    ) -> ChannelDeployResult:
        """Attempt publish with exponential backoff retry."""
        last_result: Optional[PublishResult] = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                pub = channel.publish(
                    content=content,
                    format_type=format_type,
                    narrative_id=narrative_id,
                )
                last_result = pub
                if pub.success:
                    metadata = dict(pub.metadata or {})
                    metadata.setdefault("format_type", format_type)
                    if pub.reach_estimate is not None:
                        metadata["reach_estimate"] = pub.reach_estimate
                    return ChannelDeployResult(
                        channel=channel.channel_id,
                        format_type=format_type,
                        success=True,
                        post_url=pub.post_url,
                        attempts=attempt,
                        idempotency_key=idempotency_key,
                        metadata=metadata,
                    )
                # Decide if retryable
                if not _is_retryable(pub.error_message):
                    break
                if attempt < MAX_RETRIES:
                    wait = _retry_wait_seconds(pub, attempt)
                    logger.debug(
                        "Channel %s attempt %d/%d failed, retrying in %.1fs: %s",
                        channel.channel_id, attempt, MAX_RETRIES, wait, pub.error_message,
                    )
                    time.sleep(wait)
            except Exception as exc:
                last_result = None
                logger.warning("Channel %s threw exception (attempt %d): %s", channel.channel_id, attempt, exc)
                if attempt < MAX_RETRIES:
                    time.sleep(_retry_wait_seconds(None, attempt, exc))

        err = last_result.error_message if last_result else "Exception during publish"
        return ChannelDeployResult(
            channel=channel.channel_id,
            format_type=format_type,
            success=False,
            error_message=err,
            attempts=attempt,
            idempotency_key=idempotency_key,
            metadata={
                **(dict(last_result.metadata or {}) if last_result else {}),
                "format_type": format_type,
            },
        )

    def _load_approved_formats(
        self,
        narrative_id: int,
        format_ids: Optional[List[int]],
        skip_approval: bool,
    ) -> List[Dict[str, Any]]:
        """Return content_formats records ready for deployment."""
        conn = connect()
        try:
            tenant_id = get_tenant_id()
            if format_ids:
                placeholders = ",".join("?" * len(format_ids))
                status_clause = "" if skip_approval else "AND approval_status='APPROVED'"
                rows = conn.execute(
                    f"""
                    SELECT cf.id, cf.response_id, cf.format_type, cf.content,
                           cf.approval_status, gr.approved_by
                    FROM content_formats cf
                    LEFT JOIN generated_responses gr ON gr.id = cf.response_id AND gr.tenant_id = cf.tenant_id
                    WHERE cf.narrative_id=? AND cf.tenant_id=? AND cf.id IN ({placeholders}) {status_clause}
                    """,
                    (narrative_id, tenant_id, *format_ids),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT cf.id, cf.response_id, cf.format_type, cf.content,
                           cf.approval_status, gr.approved_by
                    FROM content_formats cf
                    LEFT JOIN generated_responses gr ON gr.id = cf.response_id AND gr.tenant_id = cf.tenant_id
                    WHERE cf.narrative_id=? AND cf.tenant_id=?
                    {"AND cf.approval_status='APPROVED'" if not skip_approval else ""}
                    """,
                    (narrative_id, tenant_id),
                ).fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.error("Failed to load formats for narrative %d: %s", narrative_id, exc)
            return []
        finally:
            return_connection(conn)

    def _record_deployment(
        self,
        narrative_id: int,
        format_id: int,
        response_id: int,
        channel: str,
        result: ChannelDeployResult,
    ) -> None:
        """Write deployment record to response_deployments."""
        conn = connect()
        try:
            now = datetime.now(timezone.utc).isoformat()
            tenant_id = get_tenant_id()
            conn.execute(
                """
                INSERT INTO response_deployments
                (narrative_id, response_id, channel, deployment_status,
                 post_url, reach_estimate, error_message, retry_count, deployed_at, created_at,
                 tenant_id, idempotency_key, delivery_proof_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    narrative_id,
                    response_id,
                    channel,
                    "sent" if result.success else "failed",
                    result.post_url,
                    result.metadata.get("reach_estimate", 0) if result.metadata else 0,
                    result.error_message,
                    result.attempts - 1,
                    now if result.success else None,
                    now,
                    tenant_id,
                    result.idempotency_key,
                    json.dumps(result.metadata or {}),
                ),
            )
            conn.commit()
            deployment_row = conn.execute(
                """
                SELECT id
                FROM response_deployments
                WHERE tenant_id = ? AND idempotency_key = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (tenant_id, result.idempotency_key),
            ).fetchone()
            deployment_id = deployment_row["id"] if deployment_row else None
            if deployment_id is not None:
                record_lineage(
                    source_type="content_format",
                    source_id=str(format_id),
                    target_type="deployment",
                    target_id=str(deployment_id),
                    operation=OP_DEPLOY,
                    metadata={"channel": channel, "success": result.success},
                )
                record_lineage(
                    source_type="response",
                    source_id=str(response_id),
                    target_type="deployment",
                    target_id=str(deployment_id),
                    operation=OP_DEPLOY,
                    metadata={"channel": channel, "success": result.success},
                )
            try:
                record_audit_event(
                    actor_type="system",
                    actor_id="deployment_engine",
                    role="system",
                    action="deploy_response",
                    status="success" if result.success else "failed",
                    resource=f"deployment:{channel}",
                    detail=f"narrative_id={narrative_id} response_id={response_id} attempts={result.attempts}",
                )
            except Exception:
                pass
        except Exception as exc:
            logger.debug("Deployment record write failed: %s", exc)
        finally:
            return_connection(conn)

    def _load_existing_deployment(self, idempotency_key: str) -> Optional[Dict[str, Any]]:
        conn = connect()
        try:
            row = conn.execute(
                """
                SELECT deployment_status, post_url, error_message, retry_count
                FROM response_deployments
                WHERE tenant_id = ? AND idempotency_key = ? AND deployment_status = 'sent'
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (get_tenant_id(), idempotency_key),
            ).fetchone()
            return dict(row) if row else None
        except Exception as exc:
            logger.debug("Deployment idempotency lookup failed: %s", exc)
            return None
        finally:
            return_connection(conn)

    @staticmethod
    def _compute_idempotency_key(narrative_id: int, format_id: int, channel: str) -> str:
        raw = f"{narrative_id}:{format_id}:{channel}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _send_to_dlq(
        self,
        narrative_id: int,
        format_id: int,
        channel: str,
        error: Optional[str],
    ) -> None:
        """Send permanently failed deployment to dead letter queue."""
        import json as _json
        conn = connect()
        try:
            tenant_id = get_tenant_id()
            conn.execute(
                """
                INSERT INTO dead_letter_events
                (queue_name, stage, payload, error_message, created_at, tenant_id)
                VALUES (?,?,?,?,?,?)
                """,
                (
                    DLQ_QUEUE_NAME,
                    f"deploy:{channel}",
                    _json.dumps({"narrative_id": narrative_id, "format_id": format_id}),
                    error or "unknown",
                    datetime.now(timezone.utc).isoformat(),
                    tenant_id,
                ),
            )
            conn.commit()
            logger.debug("DLQ: narrative=%d format=%d channel=%s", narrative_id, format_id, channel)
        except Exception as exc:
            logger.debug("DLQ write failed: %s", exc)
        finally:
            return_connection(conn)

    def _evaluate_deployment_policy(self, formats: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        checks: List[Dict[str, Any]] = []
        for fmt in formats:
            decision = evaluate_deployment_gate(
                approval_status=str(fmt.get("approval_status") or "APPROVED").lower(),
                approver_id=str(fmt.get("approved_by") or ""),
                author_id="content_generator",
                actor_id="deployment_engine",
            )
            checks.append(
                {
                    "format_id": fmt.get("id"),
                    "response_id": fmt.get("response_id"),
                    "allow": decision.allow,
                    "reason": decision.reason,
                    "policy_id": decision.policy_id,
                    "evaluated_by": decision.evaluated_by,
                    "approver_id": fmt.get("approved_by"),
                }
            )
        return checks


def _is_retryable(error: Optional[str]) -> bool:
    """Decide if an error is transient (worth retrying)."""
    if not error:
        return True
    permanent = ("not configured", "not installed", "credentials", "401", "403", "404")
    return not any(p in error.lower() for p in permanent)


def _retry_wait_seconds(
    result: Optional[PublishResult],
    attempt: int,
    exc: Optional[Exception] = None,
) -> float:
    retry_after = None
    if result is not None:
        retry_after = _coerce_retry_after(result.metadata.get("retry_after_seconds"))
        if retry_after is None:
            retry_after = _extract_retry_after_from_text(result.error_message)
    if retry_after is None and exc is not None:
        retry_after = _coerce_retry_after(_extract_retry_after_from_exception(exc))
    if retry_after is not None:
        return retry_after
    return RETRY_BASE_SECS * (2 ** (attempt - 1))


def _coerce_retry_after(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        delay = float(value)
        return delay if delay > 0 else None
    except (TypeError, ValueError):
        return None


def _extract_retry_after_from_text(error_message: Optional[str]) -> Optional[float]:
    if not error_message:
        return None
    match = re.search(r"retry[- ]after[^0-9]*(\d+(?:\.\d+)?)", error_message, re.IGNORECASE)
    if match:
        return _coerce_retry_after(match.group(1))
    return None


def _extract_retry_after_from_exception(exc: Exception) -> Optional[float]:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or {}
    retry_after = headers.get("Retry-After") or headers.get("retry-after")
    coerced = _coerce_retry_after(retry_after)
    if coerced is not None:
        return coerced

    reset_header = headers.get("x-rate-limit-reset")
    try:
        if reset_header is not None:
            reset_at = float(reset_header)
            delay = reset_at - time.time()
            return delay if delay > 0 else None
    except (TypeError, ValueError):
        return None
    return None
