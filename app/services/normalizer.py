import hashlib
import uuid

from app.services.language_detector import detect_language


def compute_event_fingerprint(
    platform,
    source,
    title,
    content,
    url,
    created_at,
):
    joined = "||".join(
        [
            (platform or "").strip(),
            (source or "").strip(),
            (title or "").strip(),
            (content or "").strip(),
            (url or "").strip(),
            str(created_at or ""),
        ]
    )
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def normalize_event(
    platform,
    source,
    author,
    content,
    url,
    created_at,
    title=None,
    community=None,
    language=None,
    metadata=None
):
    # Auto-detect language from content if not explicitly provided
    if not language:
        text_for_detection = (content or "") + " " + (title or "")
        try:
            language = detect_language(text_for_detection.strip(), default="en")
        except Exception:
            language = "en"

    fingerprint = compute_event_fingerprint(
        platform=platform,
        source=source,
        title=title,
        content=content,
        url=url,
        created_at=created_at,
    )

    return {
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, fingerprint)),
        "fingerprint": fingerprint,
        "platform": platform,
        "source": source,
        "community": community,
        "author": author,
        "title": title,
        "content": content,
        "url": url,
        "created_at": created_at,
        "language": language,
        "metadata": metadata or {}
    }
