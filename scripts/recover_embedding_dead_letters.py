#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import validate_runtime_config
from app.services.logger import get_logger
from app.storage.database import get_connection, init_db
from app.storage.sql_backend import execute
from app.workers.embedding_worker import _prepare_event_for_insert

logger = get_logger("recover_embedding_dead_letters")


def recover(limit: int = 500, delete_recovered: bool = True) -> dict:
    init_db()
    conn = get_connection()
    rows = execute(
        conn,
        """
        SELECT id, payload
        FROM dead_letter_events
        WHERE stage = ? AND queue_name = ?
        ORDER BY created_at ASC
        LIMIT ?
        """,
        ("embedding_worker", "filter", limit),
    ).fetchall()

    scanned = recovered = failed = 0
    recovered_ids: list[int] = []

    for row in rows:
        scanned += 1
        try:
            payload = json.loads(row["payload"] or "{}")
            event = _prepare_event_for_insert(payload, embedding=None)
            from app.storage.database import insert_event

            insert_event(event)
            recovered += 1
            recovered_ids.append(row["id"])
        except Exception as exc:
            failed += 1
            logger.warning("Failed to recover dead letter %s: %s", row["id"], exc)

    if delete_recovered and recovered_ids:
        placeholders = ",".join("?" for _ in recovered_ids)
        execute(
            conn,
            f"DELETE FROM dead_letter_events WHERE id IN ({placeholders})",
            tuple(recovered_ids),
        )
        conn.commit()

    return {
        "scanned": scanned,
        "recovered": recovered,
        "failed": failed,
        "deleted_recovered_rows": len(recovered_ids) if delete_recovered else 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Recover embedding-worker dead letters into narrative_events")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--keep", action="store_true", help="Keep recovered dead-letter rows instead of deleting them")
    args = parser.parse_args()

    validate_runtime_config(require_openrouter=False, require_dashboard_credentials=False)
    result = recover(limit=args.limit, delete_recovered=not args.keep)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
