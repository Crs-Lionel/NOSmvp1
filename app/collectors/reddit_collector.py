from datetime import datetime, timezone

from app.services.normalizer import normalize_event
from app.services.event_bus import publish_raw
from app.services.http_client import get
from app.services.logger import get_logger

logger = get_logger("reddit_collector")


HEADERS = {
    "User-Agent": "narrative-monitor/0.1"
}


SUBREDDITS = [
    "worldnews",
    "geopolitics",
    "india",
    "indiaspeaks",
    "politics",
    "technology",
    "economics"
]


KEYWORDS = [
    "india",
    "modi",
    "indian government",
    "india china",
    "india pakistan",
    "indian economy",
    "kashmir"
]


# -----------------------------
# SUBREDDIT INGESTION
# -----------------------------
def fetch_subreddits():

    for sub in SUBREDDITS:
        try:
            logger.info(f"Fetching r/{sub}")

            url = f"https://www.reddit.com/r/{sub}/new.json?limit=25"

            response = get(url, headers=HEADERS)

            if response.status_code != 200:
                logger.warning("Reddit request failed for r/%s: %s", sub, response.status_code)
                continue

            posts = response.json()["data"]["children"]

            logger.info("Found %s posts in r/%s", len(posts), sub)

            for p in posts:

                post = p["data"]

                title = post.get("title", "")
                body = post.get("selftext", "") or title

                author = post.get("author")
                permalink = "https://reddit.com" + post.get("permalink")

                created = datetime.fromtimestamp(post.get("created_utc"), timezone.utc)

                event = normalize_event(
                    platform="reddit",
                    source="reddit",
                    community=sub,
                    author=author,
                    title=title,
                    content=body,
                    url=permalink,
                    created_at=created,
                    metadata={
                        "score": post.get("score"),
                        "comments": post.get("num_comments")
                    }
                )

                publish_raw(event)
        except Exception as exc:
            logger.warning("Reddit subreddit fetch degraded for r/%s: %s", sub, exc)


# -----------------------------
# KEYWORD SEARCH
# -----------------------------
def search_keywords():

    for keyword in KEYWORDS:
        try:
            logger.info("Searching keyword: %s", keyword)

            url = f"https://www.reddit.com/search.json?q={keyword}&limit=25"

            response = get(url, headers=HEADERS)

            if response.status_code != 200:
                logger.warning("Search failed for %s: %s", keyword, response.status_code)
                continue

            posts = response.json()["data"]["children"]

            logger.info("Found %s results for keyword %s", len(posts), keyword)

            for p in posts:

                post = p["data"]

                title = post.get("title", "")
                body = post.get("selftext", "") or title

                author = post.get("author")
                permalink = "https://reddit.com" + post.get("permalink")

                created = datetime.fromtimestamp(post.get("created_utc"), timezone.utc)

                event = normalize_event(
                    platform="reddit",
                    source="reddit",
                    community="search",
                    author=author,
                    title=title,
                    content=body,
                    url=permalink,
                    created_at=created,
                    metadata={
                        "keyword": keyword,
                        "score": post.get("score"),
                        "comments": post.get("num_comments")
                    }
                )

                publish_raw(event)
        except Exception as exc:
            logger.warning("Reddit keyword search degraded for %s: %s", keyword, exc)

def fetch_reddit():

    fetch_subreddits()
    search_keywords()
