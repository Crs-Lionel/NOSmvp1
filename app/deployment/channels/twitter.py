"""Twitter/X channel adapter - posts via Twitter API v2."""

from __future__ import annotations

import os
import re
import time
from typing import Any, Dict, List, Optional

from app.deployment.channels.base import ChannelAdapter, PublishResult
from app.services.logger import get_logger

logger = get_logger("channel.twitter")

TWEET_MAX_CHARS = 280


class TwitterChannel(ChannelAdapter):
    channel_id = "twitter"
    channel_name = "Twitter / X"
    rate_limit_rpm = 5

    def _api_key(self) -> str:
        return os.environ.get("TWITTER_API_KEY", "").strip()

    def _api_secret(self) -> str:
        return os.environ.get("TWITTER_API_SECRET", "").strip()

    def _access_token(self) -> str:
        return os.environ.get("TWITTER_ACCESS_TOKEN", "").strip()

    def _access_secret(self) -> str:
        return os.environ.get("TWITTER_ACCESS_TOKEN_SECRET", "").strip()

    def can_publish(self) -> bool:
        return bool(
            self._api_key()
            and self._api_secret()
            and self._access_token()
            and self._access_secret()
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
                error_message="Twitter credentials not configured (TWITTER_API_KEY etc.)",
            )

        try:
            import tweepy  # type: ignore
        except ImportError:
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message="tweepy not installed - pip install tweepy",
            )

        try:
            client = tweepy.Client(
                consumer_key=self._api_key(),
                consumer_secret=self._api_secret(),
                access_token=self._access_token(),
                access_token_secret=self._access_secret(),
            )
        except Exception as exc:
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=f"Twitter client init failed: {exc}",
            )

        if format_type == "thread":
            return self._post_thread(client, content, narrative_id)
        return self._post_tweet(client, content[:TWEET_MAX_CHARS], narrative_id)

    def _post_tweet(self, client: Any, text: str, narrative_id: int) -> PublishResult:
        try:
            resp = client.create_tweet(text=text[:TWEET_MAX_CHARS])
            tweet_id = resp.data.get("id") if resp.data else None
            post_url = f"https://twitter.com/i/web/status/{tweet_id}" if tweet_id else None
            logger.info("Twitter: narrative=%d tweet_id=%s", narrative_id, tweet_id)
            return PublishResult(
                success=True,
                channel=self.channel_id,
                post_url=post_url,
                reach_estimate=None,
                metadata={"tweet_id": tweet_id},
            )
        except Exception as exc:
            logger.warning("Twitter post failed: %s", exc)
            return PublishResult(
                success=False,
                channel=self.channel_id,
                error_message=str(exc),
                metadata=_retry_metadata(exc),
            )

    def _post_thread(self, client: Any, content: str, narrative_id: int) -> PublishResult:
        tweets = _parse_thread(content)
        if not tweets:
            return self._post_tweet(client, content[:TWEET_MAX_CHARS], narrative_id)

        tweet_ids: List[str] = []
        reply_to: Optional[str] = None
        last_url: Optional[str] = None

        for tweet_text in tweets:
            try:
                kwargs: Dict[str, Any] = {"text": tweet_text[:TWEET_MAX_CHARS]}
                if reply_to:
                    kwargs["reply"] = {"in_reply_to_tweet_id": reply_to}
                resp = client.create_tweet(**kwargs)
                tweet_id = resp.data.get("id") if resp.data else None
                if tweet_id:
                    tweet_ids.append(tweet_id)
                    reply_to = tweet_id
                    last_url = f"https://twitter.com/i/web/status/{tweet_id}"
            except Exception as exc:
                logger.warning("Thread tweet %d failed: %s", len(tweet_ids) + 1, exc)
                if not tweet_ids:
                    return PublishResult(
                        success=False,
                        channel=self.channel_id,
                        error_message=str(exc),
                        metadata=_retry_metadata(exc),
                    )
                break

        success = len(tweet_ids) > 0
        logger.info(
            "Twitter thread: narrative=%d tweets=%d/%d",
            narrative_id,
            len(tweet_ids),
            len(tweets),
        )
        return PublishResult(
            success=success,
            channel=self.channel_id,
            post_url=last_url,
            metadata={"tweet_ids": tweet_ids, "thread_length": len(tweets)},
        )


def _parse_thread(content: str) -> List[str]:
    lines = [line.strip() for line in content.strip().splitlines() if line.strip()]
    tweets = []
    for line in lines:
        match = re.match(r"^\d+/\s*(.+)$", line)
        if match:
            tweets.append(match.group(1).strip())
        elif tweets:
            tweets[-1] = tweets[-1] + " " + line
    return tweets or lines


def _retry_metadata(exc: Exception) -> Dict[str, Any]:
    retry_after = _extract_retry_after_seconds(exc)
    if retry_after is None:
        return {}
    return {"retry_after_seconds": retry_after}


def _extract_retry_after_seconds(exc: Exception) -> Optional[float]:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or {}

    retry_after = headers.get("Retry-After") or headers.get("retry-after")
    try:
        if retry_after is not None:
            delay = float(retry_after)
            return delay if delay > 0 else None
    except (TypeError, ValueError):
        return None

    reset_at = headers.get("x-rate-limit-reset")
    try:
        if reset_at is not None:
            delay = float(reset_at) - time.time()
            return delay if delay > 0 else None
    except (TypeError, ValueError):
        return None
    return None
