from datetime import datetime, timezone
from typing import Optional

from app.storage.database import get_connection
from app.storage.sql_backend import execute, scalar


def update_narrative_memory(fingerprint, label, risk, velocity, posts):
    conn = get_connection()
    cursor = conn.cursor()

    execute(
        cursor,
        "SELECT id, total_posts FROM narrative_memory WHERE narrative_label=?",
        (label,)
    )

    row = cursor.fetchone()

    now = datetime.utcnow()

    if row:

        narrative_id = scalar(row)
        old_posts = scalar(row, index=1)

        execute(
            cursor,
            """
            UPDATE narrative_memory
            SET
                last_seen=?,
                total_posts=?,
                risk_level=?,
                velocity=?
            WHERE id=?
            """,
            (
                now,
                old_posts + posts,
                risk,
                velocity,
                narrative_id
            )
        )

    else:

        execute(
            cursor,
            """
            INSERT INTO narrative_memory
            (
                fingerprint,
                narrative_label,
                first_seen,
                last_seen,
                total_posts,
                risk_level,
                velocity
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fingerprint,
                label,
                now,
                now,
                posts,
                risk,
                velocity
            )
        )

    conn.commit()


def get_hours_since_last_activity(fingerprint: str) -> Optional[float]:
    """Return hours elapsed since last_seen for a known narrative fingerprint.

    Returns None if the fingerprint has no memory record (new narrative).
    """
    try:
        conn = get_connection()
        row = conn.execute(
            "SELECT last_seen FROM narrative_memory WHERE fingerprint = ? LIMIT 1",
            (fingerprint,),
        ).fetchone()
        if row is None:
            return None
        last_seen_raw = row[0]
        if last_seen_raw is None:
            return None
        if isinstance(last_seen_raw, str):
            last_seen = datetime.fromisoformat(last_seen_raw.replace("Z", "+00:00"))
        else:
            last_seen = last_seen_raw
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - last_seen
        return delta.total_seconds() / 3600.0
    except Exception:
        return None
