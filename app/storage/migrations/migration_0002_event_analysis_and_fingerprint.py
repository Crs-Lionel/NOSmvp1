import hashlib


def _column_exists(cursor, table_name, column_name):
    rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(row[1] == column_name for row in rows)


def _backfill_event_fingerprints(cursor):
    rows = cursor.execute(
        """
        SELECT event_id, platform, source, title, content, url, created_at
        FROM narrative_events
        WHERE fingerprint IS NULL OR fingerprint = ''
        """
    ).fetchall()

    for row in rows:
        payload = "||".join(
            [
                (row[1] or "").strip(),
                (row[2] or "").strip(),
                (row[3] or "").strip(),
                (row[4] or "").strip(),
                (row[5] or "").strip(),
                str(row[6] or ""),
            ]
        )
        fingerprint = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        cursor.execute(
            "UPDATE narrative_events SET fingerprint = ? WHERE event_id = ?",
            (fingerprint, row[0]),
        )


def _deduplicate_event_fingerprints(cursor):
    duplicate_groups = cursor.execute(
        """
        SELECT fingerprint
        FROM narrative_events
        WHERE fingerprint IS NOT NULL AND fingerprint != ''
        GROUP BY fingerprint
        HAVING COUNT(*) > 1
        """
    ).fetchall()

    for group in duplicate_groups:
        fingerprint = group[0]
        rows = cursor.execute(
            """
            SELECT rowid
            FROM narrative_events
            WHERE fingerprint = ?
            ORDER BY datetime(created_at) DESC, rowid DESC
            """,
            (fingerprint,),
        ).fetchall()

        for row in rows[1:]:
            cursor.execute("DELETE FROM narrative_events WHERE rowid = ?", (row[0],))


def apply(cursor):
    if not _column_exists(cursor, "narrative_events", "analysis"):
        cursor.execute("ALTER TABLE narrative_events ADD COLUMN analysis TEXT")

    if not _column_exists(cursor, "narrative_events", "fingerprint"):
        cursor.execute("ALTER TABLE narrative_events ADD COLUMN fingerprint TEXT")

    if not _column_exists(cursor, "narrative_memory", "fingerprint"):
        cursor.execute("ALTER TABLE narrative_memory ADD COLUMN fingerprint TEXT")

    _backfill_event_fingerprints(cursor)
    _deduplicate_event_fingerprints(cursor)

    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_events_fingerprint ON narrative_events(fingerprint)"
    )
