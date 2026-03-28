"""Base channel adapter interface.

Every channel adapter inherits from ChannelAdapter and implements `publish()`.
The DeploymentEngine calls `can_publish()` before attempting publish.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class PublishResult:
    """Standardised result returned by every channel adapter."""
    success:        bool
    channel:        str
    post_url:       Optional[str] = None
    reach_estimate: Optional[int] = None
    error_message:  Optional[str] = None
    metadata:       Dict[str, Any] = field(default_factory=dict)


class ChannelAdapter(ABC):
    """Abstract base for all deployment channel adapters."""

    # Convention for all channel adapters:
    # - Read credentials from os.environ inside can_publish() and publish(),
    #   not at module import time. Module-level reads make env patching in
    #   tests ineffective and require full process restarts to pick up changes.
    # - Prefer small private helpers like _url(), _token(), _secret() that
    #   resolve environment values at call time.
    # - If a DEPLOY_*_SECRET env var is present, include an
    #   X-Narrative-Signature HMAC-SHA256 header for outbound payloads.

    #: Machine-readable channel identifier (e.g. "twitter", "telegram")
    channel_id: str = "base"

    #: Human-readable display name
    channel_name: str = "Base Channel"

    #: Rate limit in publishes per minute (0 = unlimited)
    rate_limit_rpm: int = 0

    def can_publish(self) -> bool:
        """Return True if this channel is configured and ready.

        Checks for required env vars / credentials.  Always safe to call.
        """
        return False

    @abstractmethod
    def publish(
        self,
        content: str,
        format_type: str,
        narrative_id: int,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> PublishResult:
        """Publish content to the channel.

        Args:
            content:      The text/script/prompt to publish.
            format_type:  e.g. 'social_post', 'thread', 'article'
            narrative_id: For audit trail reference.
            metadata:     Optional extra data (platform-specific).

        Returns:
            PublishResult with success flag and optional post_url.
        """
        ...

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} channel={self.channel_id} ready={self.can_publish()}>"
