"""Webhook channel adapter - POST JSON payload to a configured URL.

Used for: custom CMS integrations, internal dashboards, Slack/Discord webhooks,
n8n/Zapier automation, or any HTTP endpoint that accepts a JSON body.

Config:
    DEPLOY_WEBHOOK_URL    - target URL (required)
    DEPLOY_WEBHOOK_TOKEN  - Bearer token for Authorization header (optional)
    DEPLOY_WEBHOOK_SECRET - HMAC secret for X-Narrative-Signature (optional)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.deployment.channels.base import ChannelAdapter, PublishResult
from app.services.logger import get_logger

logger = get_logger("channel.webhook")

_TIMEOUT_SECS = 10


class WebhookChannel(ChannelAdapter):
    channel_id = "webhook"
    channel_name = "Webhook"
    rate_limit_rpm = 60

    def _url(self) -> str:
        return os.environ.get("DEPLOY_WEBHOOK_URL", "").strip()

    def _token(self) -> str:
        return os.environ.get("DEPLOY_WEBHOOK_TOKEN", "").strip()

    def _secret(self) -> str:
        return os.environ.get("DEPLOY_WEBHOOK_SECRET", "").strip()

    def _signature(self, body: bytes) -> str | None:
        secret = self._secret()
        if not secret:
            return None
        digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        return f"sha256={digest}"

    def can_publish(self) -> bool:
        return bool(self._url())

    def publish(
        self,
        content: str,
        format_type: str,
        narrative_id: int,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> PublishResult:
        webhook_url = self._url()
        if not webhook_url:
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message="DEPLOY_WEBHOOK_URL not configured",
            )

        payload = {
            "narrative_id": narrative_id,
            "format_type": format_type,
            "content": content,
            "published_at": datetime.now(timezone.utc).isoformat(),
            **(metadata or {}),
        }

        try:
            body = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                webhook_url,
                data=body,
                method="POST",
                headers={"Content-Type": "application/json"},
            )

            signature = self._signature(body)
            if signature:
                req.add_header("X-Narrative-Signature", signature)

            token = self._token()
            if token:
                req.add_header("Authorization", f"Bearer {token}")

            with urllib.request.urlopen(req, timeout=_TIMEOUT_SECS) as resp:
                status_code = resp.getcode()
                if 200 <= status_code < 300:
                    logger.info(
                        "Webhook: narrative=%d format=%s -> %s [%d]",
                        narrative_id,
                        format_type,
                        webhook_url,
                        status_code,
                    )
                    return PublishResult(
                        success=True,
                        channel=self.channel_id,
                        post_url=webhook_url,
                        metadata={
                            "http_status": status_code,
                            "signature_present": signature is not None,
                        },
                    )
                return PublishResult(
                    success=False,
                    channel=self.channel_id,
                    error_message=f"HTTP {status_code}",
                    metadata={"signature_present": signature is not None},
                )
        except urllib.error.HTTPError as exc:
            logger.warning("Webhook publish failed: HTTP %d", exc.code)
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=f"HTTP {exc.code}",
                metadata={"signature_present": self._secret() != ""},
            )
        except Exception as exc:
            logger.warning("Webhook publish failed: %s", exc)
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=str(exc),
                metadata={"signature_present": self._secret() != ""},
            )
