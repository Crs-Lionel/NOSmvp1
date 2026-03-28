"""RSS collector — India-focused news feeds with keyword relevance filtering.

Feeds are split into two tiers:
  INDIA_FEEDS    — India-specific outlets (The Hindu, NDTV, Indian Express, etc.)
                   Articles always pass — they are contextually relevant by source.
  GLOBAL_FEEDS   — International outlets (BBC, Al Jazeera, Reuters, NYT)
                   Articles only pass if they match INDIA_KEYWORDS in title or summary.

Optional env overrides:
  RSS_INDIA_FEEDS   — comma-separated URLs to replace INDIA_FEEDS
  RSS_GLOBAL_FEEDS  — comma-separated URLs to replace GLOBAL_FEEDS
  RSS_EXTRA_KEYWORDS — comma-separated extra keywords (added to INDIA_KEYWORDS)
  RSS_MAX_PER_FEED  — max articles per feed per run (default: 50)
"""

import re
import time
from datetime import datetime, timezone
from html import unescape

import feedparser

from app.config.settings import get_settings
from app.services.event_bus import publish_raw
from app.services.logger import get_logger
from app.services.normalizer import normalize_event

logger = get_logger("rss_collector")

# ── India-specific outlets — no keyword filter needed ────────────────────────
INDIA_FEEDS = [
    "https://www.thehindu.com/feeder/default.rss",
    "https://feeds.feedburner.com/ndtvnews-top-stories",
    "https://indianexpress.com/feed/",
    "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
    "https://www.hindustantimes.com/rss/topnews/rssfeed.xml",
    "https://www.livemint.com/rss/news",
    "https://economictimes.indiatimes.com/rssfeedstopstories.cms",
    "https://www.thewire.in/feed",
    "https://scroll.in/feed",
    "https://theprint.in/feed/",
]

# ── Global outlets — filtered by INDIA_KEYWORDS ──────────────────────────────
GLOBAL_FEEDS = [
    "http://feeds.bbci.co.uk/news/world/asia/rss.xml",   # BBC Asia (not world)
    "https://www.aljazeera.com/xml/rss/all.xml",
    "https://feeds.reuters.com/reuters/worldNews",
    "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
]

# ── Keywords that make a global article relevant to India ────────────────────
INDIA_KEYWORDS = {
    # Country / region
    "india", "indian", "bharat", "hindustan", "subcontinent", "south asia",
    # Cities / states
    "delhi", "mumbai", "bangalore", "bengaluru", "chennai", "kolkata",
    "hyderabad", "pune", "ahmedabad", "jaipur", "lucknow", "kashmir",
    "gujarat", "maharashtra", "karnataka", "kerala", "rajasthan", "punjab",
    "uttar pradesh", "west bengal", "bihar", "assam", "manipur",
    # Political actors
    "modi", "narendra modi", "rahul gandhi", "amit shah", "yogi adityanath",
    "bjp", "congress", "aap", "ncp", "trinamool", "rss", "vhp", "bajrang dal",
    "lok sabha", "rajya sabha", "parliament of india",
    # Institutions / topics
    "rbi", "sebi", "isro", "drdo", "cbi", "ed ", "enforcement directorate",
    "supreme court of india", "high court", "election commission",
    "aadhaar", "upi", "neet", "jee", "iit", "iim",
    # Geopolitics
    "india-pakistan", "india-china", "indo-pacific", "line of control", "loc",
    "border dispute", "doklam", "galwan", "surgical strike",
    "imf india", "world bank india",
    # Economy
    "indian economy", "indian rupee", "sensex", "nifty", "bse", "nse",
    "make in india", "digital india", "atma nirbhar",
}

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    return unescape(_TAG_RE.sub(" ", text)).strip()


def _is_india_relevant(title: str, summary: str) -> bool:
    combined = (title + " " + summary).lower()
    return any(kw in combined for kw in INDIA_KEYWORDS)


def fetch_rss() -> None:
    settings = get_settings()

    # Allow env overrides
    raw_india = getattr(settings, "rss_india_feeds", "").strip()
    india_feeds = [f.strip() for f in raw_india.split(",") if f.strip()] if raw_india else INDIA_FEEDS

    raw_global = getattr(settings, "rss_global_feeds", "").strip()
    global_feeds = [f.strip() for f in raw_global.split(",") if f.strip()] if raw_global else GLOBAL_FEEDS

    extra_kw = getattr(settings, "rss_extra_keywords", "").strip()
    active_keywords = set(INDIA_KEYWORDS)
    if extra_kw:
        active_keywords.update(k.strip().lower() for k in extra_kw.split(",") if k.strip())

    max_per_feed = max(1, min(200, getattr(settings, "rss_max_per_feed", 50)))

    total = skipped = 0

    def _process_feed(feed_url: str, require_india_match: bool) -> None:
        nonlocal total, skipped
        try:
            feed = feedparser.parse(feed_url)
            if getattr(feed, "bozo", False):
                logger.warning("RSS parse warning %s: %s", feed_url, feed.bozo_exception)

            source_name = _clean(feed.feed.get("title", "rss_source"))
            entries = feed.entries[:max_per_feed]
            logger.info("RSS %s: %d entries (filter=%s)", source_name, len(entries), require_india_match)

            for entry in entries:
                title = _clean(entry.get("title", ""))
                summary = _clean(entry.get("summary", "") or "")
                content = summary or title

                if not content:
                    skipped += 1
                    continue

                # Global feeds: enforce India relevance
                if require_india_match and not _is_india_relevant(title, summary):
                    skipped += 1
                    continue

                created = datetime.now(timezone.utc)
                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    try:
                        created = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                    except Exception:
                        pass

                tags = [t.get("term", "") for t in (entry.get("tags") or [])]

                event = normalize_event(
                    platform="rss",
                    source=source_name,
                    community="news",
                    author=None,
                    title=title,
                    content=content,
                    url=entry.get("link", ""),
                    created_at=created,
                    metadata={
                        "feed_url": feed_url,
                        "tags": tags,
                        "india_filtered": require_india_match,
                    },
                )
                publish_raw(event)
                total += 1

        except Exception:
            logger.exception("RSS collector failed for %s", feed_url)

    # India feeds — no keyword filter
    for i, url in enumerate(india_feeds):
        if i > 0:
            time.sleep(0.5)
        _process_feed(url, require_india_match=False)

    # Global feeds — keyword filter enforced
    for i, url in enumerate(global_feeds):
        time.sleep(0.5)
        _process_feed(url, require_india_match=True)

    logger.info(
        "RSS collector complete total=%d skipped=%d (%.0f%% relevant)",
        total, skipped,
        100 * total / max(1, total + skipped),
    )


# ═══════════════════════════════════════════════════════════════════════════
# CollectorStrategy — Tier 3 RSS (no API key, always available)
# ═══════════════════════════════════════════════════════════════════════════

from app.collectors.base import CollectorStrategy  # noqa: E402


class RSSStrategy(CollectorStrategy):
    """Tier 3 — RSS / Atom feeds from major outlets (no API key)."""
    tier                 = 3
    platform             = "news"
    source_id            = "rss_feeds"
    reliability_baseline = 0.70

    def is_available(self) -> bool:
        return True

    def collect(self) -> list[dict]:
        collected: list[dict] = []
        import app.storage.database as _db
        _orig = _db.insert_event
        _db.insert_event = lambda ev: collected.append(ev)
        try:
            fetch_rss()
        finally:
            _db.insert_event = _orig
        return collected
