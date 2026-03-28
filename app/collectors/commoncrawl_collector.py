"""Common Crawl collector — CDX Index API + WARC HTTP range fetch.

Queries the Common Crawl CDX Index to find recent crawl snapshots of
monitored news domains, then fetches the compressed WARC record via HTTP
Range request and extracts article text.

No AWS credentials required — data is served over HTTPS from
https://data.commoncrawl.org/.

References:
    https://commoncrawl.org/blog/navigating-the-warc-format
    https://github.com/internetarchive/wayback/blob/master/wayback-cdx-server/README.md
"""

import gzip
import io
from datetime import datetime, timezone
from typing import List, Optional

from app.config.settings import get_settings
from app.services.normalizer import normalize_event
from app.services.event_bus import publish_raw
from app.services.http_client import get
from app.services.logger import get_logger

logger = get_logger("commoncrawl_collector")

SOURCE = "commoncrawl"
CDX_API = "https://index.commoncrawl.org/{index}-index"
DATA_BASE = "https://data.commoncrawl.org"

HEADERS = {
    "User-Agent": "narrative-monitor/1.0 (research; non-commercial)",
    "Accept": "application/json",
}

# Default domains — overridable via COMMONCRAWL_DOMAINS env var (comma-separated)
DEFAULT_DOMAINS: List[str] = [
    "timesofindia.indiatimes.com",
    "thehindu.com",
    "ndtv.com",
    "dawn.com",
    "globaltimes.cn",
    "rt.com",
    "aljazeera.com",
    "reuters.com",
]

PATH_KEYWORDS: List[str] = [
    "india", "pakistan", "china", "kashmir", "ukraine",
    "russia", "election", "military", "sanctions", "protest",
    "border", "disinformation", "propaganda",
]


def _url_relevant(url: str) -> bool:
    lower = url.lower()
    return any(kw in lower for kw in PATH_KEYWORDS)


def _parse_warc_text(raw_bytes: bytes) -> Optional[str]:
    """Extract HTTP body text from a raw (possibly gzipped) WARC record."""
    try:
        try:
            data = gzip.decompress(raw_bytes)
        except Exception:
            data = raw_bytes

        text = data.decode("utf-8", errors="replace")

        # Split WARC header / HTTP header / body
        parts = text.split("\r\n\r\n", 2)
        body = parts[-1] if len(parts) >= 2 else text

        # Strip HTML tags
        import re
        body = re.sub(r"<[^>]+>", " ", body)
        body = re.sub(r"&[a-zA-Z]+;", " ", body)
        body = re.sub(r"\s+", " ", body).strip()
        return body[:3000] if body else None
    except Exception:
        return None


def _fetch_warc_record(filename: str, offset: int, length: int) -> Optional[str]:
    """Fetch a single WARC record via HTTP Range and return extracted text."""
    url = f"{DATA_BASE}/{filename}"
    range_header = f"bytes={offset}-{offset + length - 1}"
    try:
        resp = get(
            url,
            source=SOURCE,
            headers={**HEADERS, "Range": range_header},
            timeout=20,
        )
        if resp.status_code not in (200, 206):
            return None
        return _parse_warc_text(resp.content)
    except Exception as exc:
        logger.debug("WARC fetch failed (%s): %s", url, exc)
        return None


def _fetch_domain(domain: str, index: str, max_results: int) -> int:
    """Query CDX for one domain and fetch WARC records. Returns published count."""
    params = {
        "url": f"*.{domain}/*",
        "output": "json",
        "fl": "timestamp,url,filename,offset,length,status,mime",
        "filter": "status:200",
        "filter2": "mime:text/html",
        "limit": max_results,
        "collapse": "urlkey",
    }
    cdx_url = CDX_API.format(index=index)

    try:
        resp = get(cdx_url, source=SOURCE, headers=HEADERS, params=params)
        if resp.status_code != 200:
            logger.warning("CC CDX returned %s for %s", resp.status_code, domain)
            return 0

        rows = resp.json()
        if not rows or len(rows) < 2:
            return 0

        header = rows[0]
        records = rows[1:]

        try:
            ts_idx = header.index("timestamp")
            url_idx = header.index("url")
            fn_idx = header.index("filename")
            off_idx = header.index("offset")
            len_idx = header.index("length")
        except ValueError as exc:
            logger.warning("CC CDX header mismatch for %s: %s", domain, exc)
            return 0

        published = 0
        for row in records:
            if len(row) <= max(ts_idx, url_idx, fn_idx, off_idx, len_idx):
                continue

            orig_url = row[url_idx]
            if not _url_relevant(orig_url):
                continue

            timestamp = row[ts_idx]
            filename = row[fn_idx]
            offset = int(row[off_idx])
            length = int(row[len_idx])

            try:
                created_at = datetime.strptime(timestamp, "%Y%m%d%H%M%S").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                created_at = datetime.now(timezone.utc)

            content = _fetch_warc_record(filename, offset, length)
            if not content or len(content) < 100:
                continue

            path = orig_url.split("//")[-1].split("/", 1)[-1]
            title = path.replace("-", " ").replace("/", " › ")[:200] or orig_url

            event = normalize_event(
                platform=SOURCE,
                source=SOURCE,
                community=domain,
                author=domain,
                title=title,
                content=content,
                url=orig_url,
                created_at=created_at,
                metadata={
                    "domain": domain,
                    "cc_index": index,
                    "warc_filename": filename,
                    "warc_offset": offset,
                    "source_type": "web_crawl",
                },
            )
            publish_raw(event)
            published += 1

        logger.info("CommonCrawl %s: published %s articles", domain, published)
        return published

    except Exception as exc:
        logger.warning("CommonCrawl collector degraded for %s: %s", domain, exc)
        return 0


def fetch_commoncrawl() -> None:
    """Entry point called by the ingestion pipeline."""
    settings = get_settings()
    index = settings.commoncrawl_index
    max_per = settings.commoncrawl_max_per_domain

    # Allow override via env
    if settings.commoncrawl_domains:
        domains = [d.strip() for d in settings.commoncrawl_domains.split(",") if d.strip()]
    else:
        domains = DEFAULT_DOMAINS

    logger.info(
        "Starting Common Crawl collector — index=%s, domains=%s, max_per_domain=%s",
        index, len(domains), max_per,
    )

    total = 0
    for domain in domains:
        total += _fetch_domain(domain, index, max_per)

    logger.info("Common Crawl collector done — total events: %s", total)
