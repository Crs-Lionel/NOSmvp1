"""Reddit channel adapter - submits posts via Reddit API (PRAW)."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from app.deployment.channels.base import ChannelAdapter, PublishResult
from app.services.logger import get_logger

logger = get_logger("channel.reddit")

_USER_AGENT = "narrative-os/1.0 counter-narrative deployment"
_BODY_MAX = 10_000


class RedditChannel(ChannelAdapter):
    channel_id = "reddit"
    channel_name = "Reddit"
    rate_limit_rpm = 3

    def _client_id(self) -> str:
        return os.environ.get("REDDIT_CLIENT_ID", "").strip()

    def _client_secret(self) -> str:
        return os.environ.get("REDDIT_CLIENT_SECRET", "").strip()

    def _username(self) -> str:
        return os.environ.get("REDDIT_USERNAME", "").strip()

    def _password(self) -> str:
        return os.environ.get("REDDIT_PASSWORD", "").strip()

    def _subreddits_raw(self) -> str:
        return os.environ.get("REDDIT_SUBREDDITS", "").strip()

    def _subreddits(self) -> List[str]:
        return [s.strip().lstrip("r/") for s in self._subreddits_raw().split(",") if s.strip()]

    def can_publish(self) -> bool:
        return bool(
            self._client_id()
            and self._client_secret()
            and self._username()
            and self._password()
            and self._subreddits_raw()
        )

    def publish(
        self,
        content: str,
        format_type: str,
        narrative_id: int,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> PublishResult:
        if not self.can_publish():
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=(
                    "Reddit credentials not configured - set REDDIT_CLIENT_ID, "
                    "REDDIT_CLIENT_SECRET, REDDIT_USERNAME, REDDIT_PASSWORD, "
                    "REDDIT_SUBREDDITS"
                ),
            )

        try:
            import praw  # type: ignore
        except ImportError:
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message="praw not installed - pip install praw",
            )

        try:
            reddit = praw.Reddit(
                client_id=self._client_id(),
                client_secret=self._client_secret(),
                username=self._username(),
                password=self._password(),
                user_agent=_USER_AGENT,
            )
        except Exception as exc:
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=f"Reddit client init failed: {exc}",
            )

        subreddits = self._subreddits()
        if not subreddits:
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message="REDDIT_SUBREDDITS is empty - no subreddits to post to",
            )

        meta = metadata or {}
        title = str(meta.get("title") or f"Counter-narrative analysis #{narrative_id}")[:300]
        body = content[:_BODY_MAX]

        results = [
            self._post_to_subreddit(reddit, sub, title, body, narrative_id, format_type, meta)
            for sub in subreddits
        ]
        for result in results:
            if result.success:
                return result
        return results[-1] if results else PublishResult(
            success=False,
            channel=self.channel_id,
            error_message="No subreddits configured",
        )

    def _post_to_subreddit(
        self,
        reddit: Any,
        subreddit_name: str,
        title: str,
        body: str,
        narrative_id: int,
        format_type: str,
        metadata: Dict[str, Any],
    ) -> PublishResult:
        try:
            subreddit = reddit.subreddit(subreddit_name)
            url = metadata.get("url", "")
            if format_type == "article" and url:
                submission = subreddit.submit(title=title, url=url)
            else:
                submission = subreddit.submit(title=title, selftext=body)

            post_url = f"https://www.reddit.com{submission.permalink}"
            logger.info(
                "Reddit: narrative=%d subreddit=r/%s post_id=%s",
                narrative_id,
                subreddit_name,
                submission.id,
            )
            return PublishResult(
                success=True,
                channel=self.channel_id,
                post_url=post_url,
                reach_estimate=None,
                metadata={"post_id": submission.id, "subreddit": subreddit_name},
            )
        except Exception as exc:
            logger.warning("Reddit r/%s post failed: %s", subreddit_name, exc)
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=f"r/{subreddit_name}: {exc}",
            )
