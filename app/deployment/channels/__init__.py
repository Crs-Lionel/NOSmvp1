"""Channel adapter registry."""
from app.deployment.channels.base import ChannelAdapter, PublishResult
from app.deployment.channels.logfile import LogfileChannel
from app.deployment.channels.webhook import WebhookChannel
from app.deployment.channels.twitter import TwitterChannel
from app.deployment.channels.reddit import RedditChannel

__all__ = [
    "ChannelAdapter",
    "PublishResult",
    "LogfileChannel",
    "WebhookChannel",
    "TwitterChannel",
    "RedditChannel",
]
