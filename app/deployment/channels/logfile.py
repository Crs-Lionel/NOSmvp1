"""Logfile channel adapter — always available, writes to deployment_log.txt.

This is the default fallback channel when no platform credentials are configured.
Every deployment goes here as an audit record regardless of other channels.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.deployment.channels.base import ChannelAdapter, PublishResult
from app.services.logger import get_logger

logger = get_logger("channel.logfile")

LOG_PATH = os.environ.get("DEPLOYMENT_LOG_PATH", "deployment_log.txt")


class LogfileChannel(ChannelAdapter):
    channel_id    = "logfile"
    channel_name  = "Logfile (Audit)"
    rate_limit_rpm = 0  # unlimited

    def can_publish(self) -> bool:
        return True  # always available

    def publish(
        self,
        content: str,
        format_type: str,
        narrative_id: int,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> PublishResult:
        try:
            now = datetime.now(timezone.utc).isoformat()
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(f"\n{'='*60}\n")
                f.write(f"[{now}] narrative_id={narrative_id} format={format_type}\n")
                if metadata:
                    for k, v in metadata.items():
                        f.write(f"  {k}: {v}\n")
                f.write(f"\nCONTENT:\n{content}\n")
            logger.info("Logfile: narrative=%d format=%s written to %s", narrative_id, format_type, LOG_PATH)
            return PublishResult(
                success=True,
                channel=self.channel_id,
                post_url=f"file://{os.path.abspath(LOG_PATH)}",
                reach_estimate=0,
            )
        except Exception as exc:
            logger.warning("Logfile write failed: %s", exc)
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=str(exc),
            )
