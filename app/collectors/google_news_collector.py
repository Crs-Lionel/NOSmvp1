import feedparser
from datetime import datetime, timezone

from app.services.normalizer import normalize_event
from app.storage.database import insert_event
from app.services.logger import get_logger


logger = get_logger("google_news_collector")


GOOGLE_NEWS_FEEDS = [

    "https://news.google.com/rss/search?q=india",
    "https://news.google.com/rss/search?q=india+china",
    "https://news.google.com/rss/search?q=india+pakistan",
    "https://news.google.com/rss/search?q=indian+economy"
]


def fetch_google_news():
    logger.info("Fetching Google News RSS")

    for feed_url in GOOGLE_NEWS_FEEDS:

        try:

            feed = feedparser.parse(feed_url, agent="narrative-os/1.0")

            if getattr(feed, "bozo", False):
                logger.warning(
                    "Google News feed warning for %s: %s",
                    feed_url,
                    feed.bozo_exception
                )

            for entry in feed.entries:

                title = entry.get("title", "")
                content = entry.get("summary", "") or title

                created = datetime.now(timezone.utc)

                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    created = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)

                event = normalize_event(

                    platform="google_news",
                    source="Google News",
                    community="news",
                    author=None,
                    title=title,
                    content=content,
                    url=entry.get("link"),
                    created_at=created,

                    metadata={
                        "feed": feed_url
                    }
                )

                if not event.get("content"):
                    logger.warning("Skipping Google News entry without content for %s", feed_url)
                    continue

                insert_event(event)

        except Exception as e:
            logger.exception("Google News collector failed for %s", feed_url)
