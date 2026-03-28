"""Twitter/X collector — uses Twitter API v2 recent-search endpoint.

Requires:
  TWITTER_BEARER_TOKEN  — Bearer token from developer.twitter.com (free tier OK)

Optional:
  TWITTER_KEYWORDS      — comma-separated search terms  (default: see KEYWORDS below)
  TWITTER_MAX_RESULTS   — results per query, 10-100     (default: 50)

Free tier rate limit: 1 request per 15 min per app.  The collector runs each
keyword query with a conservative delay to stay within quota.
"""
import time
from datetime import datetime, timezone

from app.config.settings import get_settings
from app.services.http_client import get
from app.services.logger import get_logger
from app.services.normalizer import normalize_event
from app.storage.database import insert_event

logger = get_logger("twitter_collector")

_BASE_URL = "https://api.twitter.com/2/tweets/search/recent"

KEYWORDS = [
    "india",
    "modi",
    "kashmir",
    "india china",
    "india pakistan",
    "indian economy",
]

# Fields we want back from the API
_TWEET_FIELDS = "created_at,author_id,text,lang,public_metrics,entities"
_EXPANSIONS = "author_id"
_USER_FIELDS = "username,name"


def _bearer_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _parse_iso(ts: str) -> datetime:
    """Parse Twitter's ISO-8601 timestamp (Z-suffixed) to a timezone-aware datetime."""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return datetime.now(timezone.utc)


def fetch_twitter() -> None:
    settings = get_settings()

    token = getattr(settings, "twitter_bearer_token", "").strip()
    if not token:
        logger.warning("TWITTER_BEARER_TOKEN is not configured; skipping Twitter collector")
        return

    # Allow override via settings; fall back to module-level list
    raw_keywords = getattr(settings, "twitter_keywords", "").strip()
    keywords = [k.strip() for k in raw_keywords.split(",") if k.strip()] if raw_keywords else KEYWORDS

    max_results = max(10, min(100, getattr(settings, "twitter_max_results", 50)))

    headers = _bearer_headers(token)

    for i, keyword in enumerate(keywords):
        # Polite delay between requests to stay within rate limits
        if i > 0:
            time.sleep(2)

        query = f"{keyword} lang:en -is:retweet"
        params = {
            "query": query,
            "max_results": max_results,
            "tweet.fields": _TWEET_FIELDS,
            "expansions": _EXPANSIONS,
            "user.fields": _USER_FIELDS,
        }

        try:
            response = get(_BASE_URL, params=params, headers=headers)

            if response.status_code == 429:
                logger.warning("Twitter rate limit hit for keyword=%r — pausing 60s", keyword)
                time.sleep(60)
                continue

            if response.status_code == 401:
                logger.error("Twitter auth failed — check TWITTER_BEARER_TOKEN")
                return

            if response.status_code != 200:
                logger.warning("Twitter API error status=%d keyword=%r", response.status_code, keyword)
                continue

            data = response.json()
            tweets = data.get("data") or []

            # Build user_id→username map from expansions
            users = {
                u["id"]: u.get("username", "unknown")
                for u in (data.get("includes") or {}).get("users", [])
            }

            logger.info("Twitter: %d tweets for keyword=%r", len(tweets), keyword)

            for tweet in tweets:
                author_id = tweet.get("author_id", "")
                username = users.get(author_id, author_id)
                text = tweet.get("text", "")
                lang = tweet.get("lang", "en")
                metrics = tweet.get("public_metrics") or {}
                tweet_id = tweet.get("id", "")
                tweet_url = f"https://twitter.com/i/web/status/{tweet_id}" if tweet_id else ""
                created_at = _parse_iso(tweet.get("created_at", ""))

                event = normalize_event(
                    platform="twitter",
                    source="twitter",
                    community="twitter",
                    author=username,
                    title=text[:140],
                    content=text,
                    url=tweet_url,
                    created_at=created_at,
                    language=lang,
                    metadata={
                        "tweet_id": tweet_id,
                        "keyword": keyword,
                        "retweet_count": metrics.get("retweet_count", 0),
                        "like_count": metrics.get("like_count", 0),
                        "reply_count": metrics.get("reply_count", 0),
                    },
                )
                insert_event(event)

        except Exception:
            logger.exception("Twitter collector failed for keyword=%r", keyword)


# ═══════════════════════════════════════════════════════════════════════════
# Multi-tier chain
# ═══════════════════════════════════════════════════════════════════════════

from app.collectors.base import CollectorStrategy, MultiTierCollector  # noqa: E402


class TwitterAPIv2Strategy(CollectorStrategy):
    """Tier 1 — official Twitter API v2."""
    tier                 = 1
    platform             = "twitter"
    source_id            = "twitter_api_v2"
    reliability_baseline = 1.0

    def is_available(self) -> bool:
        return bool(getattr(get_settings(), "twitter_bearer_token", "").strip())

    def collect(self) -> list[dict]:
        settings    = get_settings()
        token       = settings.twitter_bearer_token.strip()
        raw_kw      = getattr(settings, "twitter_keywords", "").strip()
        keywords    = [k.strip() for k in raw_kw.split(",") if k.strip()] if raw_kw else KEYWORDS
        max_results = max(10, min(100, getattr(settings, "twitter_max_results", 50)))
        headers     = _bearer_headers(token)
        events: list[dict] = []

        for i, keyword in enumerate(keywords):
            if i > 0:
                time.sleep(2)
            query  = f"{keyword} lang:en -is:retweet"
            params = {
                "query":        query,
                "max_results":  max_results,
                "tweet.fields": _TWEET_FIELDS,
                "expansions":   _EXPANSIONS,
                "user.fields":  _USER_FIELDS,
            }
            response = get(_BASE_URL, params=params, headers=headers)
            if response.status_code == 429:
                logger.warning("Twitter rate limit — pausing 60s")
                time.sleep(60)
                continue
            if response.status_code == 401:
                raise RuntimeError("Twitter auth failed — check TWITTER_BEARER_TOKEN")
            if response.status_code != 200:
                continue
            data   = response.json()
            tweets = data.get("data") or []
            users  = {
                u["id"]: u.get("username", "unknown")
                for u in (data.get("includes") or {}).get("users", [])
            }
            for tweet in tweets:
                author_id  = tweet.get("author_id", "")
                username   = users.get(author_id, author_id)
                text       = tweet.get("text", "")
                lang       = tweet.get("lang", "en")
                metrics    = tweet.get("public_metrics") or {}
                tweet_id   = tweet.get("id", "")
                tweet_url  = f"https://twitter.com/i/web/status/{tweet_id}" if tweet_id else ""
                created_at = _parse_iso(tweet.get("created_at", ""))
                events.append(normalize_event(
                    platform="twitter", source="twitter", community="twitter",
                    author=username, title=text[:140], content=text,
                    url=tweet_url, created_at=created_at, language=lang,
                    metadata={
                        "tweet_id": tweet_id, "keyword": keyword,
                        "retweet_count": metrics.get("retweet_count", 0),
                        "like_count":    metrics.get("like_count", 0),
                        "reply_count":   metrics.get("reply_count", 0),
                    },
                ))
        return events


def _build_twitter_chain() -> MultiTierCollector:
    from app.collectors.snscrape_collector import SnscrapeTwitterStrategy
    from app.collectors.nitter_collector import NitterStrategy
    from app.collectors.gdelt_collector import GdeltStrategy
    from app.collectors.xscraper_collector import XScraperStrategy
    return MultiTierCollector("twitter", [
        TwitterAPIv2Strategy(),
        XScraperStrategy(),
        SnscrapeTwitterStrategy(),
        NitterStrategy(),
        GdeltStrategy(),
    ])


TWITTER_CHAIN: MultiTierCollector = _build_twitter_chain()
