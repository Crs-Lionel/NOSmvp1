"""
Data Retention Enforcement Worker.

Runs daily at 02:00 UTC (or on-demand via --run-now).
Enforces configured retention windows by hard-deleting rows older than the
threshold from each data category.

Configuration (environment variables):
    DATA_RETENTION_DAYS   — max age for narrative events / responses (default 90)
    AUDIT_RETENTION_DAYS  — max age for audit records (default 365)

Tables purged:
    narrative_events        — raw ingested events
    generated_responses     — LLM-generated counter-narratives
    response_deployments    — deployment records
    content_formats         — image/audio/format assets

Tables preserved (compliance):
    approval_audit          — operator actions (honoured up to AUDIT_RETENTION_DAYS)
    schema_migrations       — never deleted
    tenants / tenant_api_keys — never deleted

Each purge run writes one row to `data_retention_audit` for compliance evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import get_settings
from app.services.logger import get_logger
from app.storage.database import get_connection

logger = get_logger("retention_worker")

# ── Configuration ──────────────────────────────────────────────────────────────

def _cfg_days(env_key: str, default: int) -> int:
    """Fallback reader for CLI --data-days / --audit-days overrides only.
    Normal startup reads through get_settings() instead."""
    try:
        return max(1, int(os.environ.get(env_key, default)))
    except ValueError:
        return default


DATA_RETENTION_DAYS_DEFAULT = 90
AUDIT_RETENTION_DAYS_DEFAULT = 365

# ── Schema bootstrap ───────────────────────────────────────────────────────────

_CREATE_AUDIT_TABLE = """
CREATE TABLE IF NOT EXISTS data_retention_audit (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at         TEXT NOT NULL,
    table_name     TEXT NOT NULL,
    rows_deleted   INTEGER NOT NULL DEFAULT 0,
    cutoff_date    TEXT NOT NULL,
    retention_days INTEGER NOT NULL,
    status         TEXT NOT NULL DEFAULT 'ok',
    error_message  TEXT
)
"""


def _ensure_audit_table(cursor) -> None:
    cursor.execute(_CREATE_AUDIT_TABLE)


# ── Purge helpers ──────────────────────────────────────────────────────────────

def _cutoff_iso(days: int) -> str:
    """ISO-8601 date-time string for 'now minus *days* days'."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    return cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")


def _purge_table(
    cursor,
    table: str,
    date_column: str,
    retention_days: int,
) -> dict:
    """Delete rows older than *retention_days* from *table*. Returns audit entry."""
    run_at = datetime.now(timezone.utc).isoformat()
    cutoff = _cutoff_iso(retention_days)
    status = "ok"
    rows_deleted = 0
    error_message = None

    try:
        cursor.execute(
            f"DELETE FROM {table} WHERE {date_column} < ?",  # noqa: S608
            (cutoff,),
        )
        rows_deleted = cursor.rowcount
        logger.info("Purged %d rows from %s (cutoff %s)", rows_deleted, table, cutoff)
    except Exception as exc:
        status = "error"
        error_message = str(exc)
        logger.error("Failed to purge %s: %s", table, exc)

    return {
        "run_at": run_at,
        "table_name": table,
        "rows_deleted": rows_deleted,
        "cutoff_date": cutoff,
        "retention_days": retention_days,
        "status": status,
        "error_message": error_message,
    }


def _write_audit(cursor, entry: dict) -> None:
    cursor.execute(
        """
        INSERT INTO data_retention_audit
            (run_at, table_name, rows_deleted, cutoff_date, retention_days, status, error_message)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry["run_at"],
            entry["table_name"],
            entry["rows_deleted"],
            entry["cutoff_date"],
            entry["retention_days"],
            entry["status"],
            entry["error_message"],
        ),
    )


# ── Main purge run ─────────────────────────────────────────────────────────────

# (table_name, date_column, use_audit_retention)
_PURGE_SPEC: list[tuple[str, str, bool]] = [
    ("narrative_events",     "created_at", False),
    ("generated_responses",  "created_at", False),
    ("response_deployments", "deployed_at", False),
    ("content_formats",      "created_at", False),
    ("approval_audit",       "created_at", True),   # longer audit retention
]


def run_retention_purge(
    data_retention_days: int | None = None,
    audit_retention_days: int | None = None,
    dry_run: bool = False,
) -> list[dict]:
    """Execute one retention purge cycle.

    Args:
        data_retention_days: Override DATA_RETENTION_DAYS env var.
        audit_retention_days: Override AUDIT_RETENTION_DAYS env var.
        dry_run: If True, log what would be deleted without committing.

    Returns:
        List of audit entry dicts (one per table).
    """
    settings = get_settings()
    data_days = data_retention_days or settings.data_retention_days
    audit_days = audit_retention_days or settings.audit_retention_days

    logger.info(
        "Starting retention purge — data_days=%d audit_days=%d dry_run=%s",
        data_days, audit_days, dry_run,
    )

    entries: list[dict] = []

    conn = get_connection()
    cursor = conn.cursor()
    _ensure_audit_table(cursor)

    for table, date_col, is_audit in _PURGE_SPEC:
        retention = audit_days if is_audit else data_days

        if dry_run:
            cutoff = _cutoff_iso(retention)
            try:
                cursor.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {date_col} < ?",  # noqa: S608
                    (cutoff,),
                )
                row = cursor.fetchone()
                count = row[0] if row else 0
            except Exception:
                count = -1
            entry = {
                "run_at": datetime.now(timezone.utc).isoformat(),
                "table_name": table,
                "rows_deleted": count,
                "cutoff_date": cutoff,
                "retention_days": retention,
                "status": "dry_run",
                "error_message": None,
            }
            logger.info("[DRY RUN] Would delete %d rows from %s (cutoff %s)", count, table, cutoff)
        else:
            entry = _purge_table(cursor, table, date_col, retention)
            _write_audit(cursor, entry)

        entries.append(entry)

    if not dry_run:
        conn.commit()

    conn.close()

    total_deleted = sum(e["rows_deleted"] for e in entries if e["status"] == "ok")
    logger.info("Retention purge complete — total rows deleted: %d", total_deleted)
    return entries


# ── Scheduler (simple blocking sleep loop) ────────────────────────────────────

def _seconds_until_next_02utc() -> float:
    """Seconds until 02:00 UTC tomorrow."""
    now = datetime.now(timezone.utc)
    target = now.replace(hour=2, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def run_scheduler() -> None:
    """Block forever, running a purge every day at 02:00 UTC."""
    logger.info("Retention worker started — will purge daily at 02:00 UTC")
    while True:
        wait = _seconds_until_next_02utc()
        logger.info("Next retention purge in %.0f seconds (at 02:00 UTC)", wait)
        time.sleep(wait)
        try:
            run_retention_purge()
        except Exception as exc:
            logger.error("Retention purge failed: %s", exc)


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Data retention enforcement worker")
    parser.add_argument("--run-now", action="store_true", help="Run one purge cycle immediately and exit")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be deleted without committing")
    parser.add_argument("--data-days", type=int, default=None, help="Override DATA_RETENTION_DAYS")
    parser.add_argument("--audit-days", type=int, default=None, help="Override AUDIT_RETENTION_DAYS")
    args = parser.parse_args()

    if args.run_now or args.dry_run:
        entries = run_retention_purge(
            data_retention_days=args.data_days,
            audit_retention_days=args.audit_days,
            dry_run=args.dry_run,
        )
        for e in entries:
            mark = "[DRY]" if e["status"] == "dry_run" else "[OK]" if e["status"] == "ok" else "[ERR]"
            print(f"{mark} {e['table_name']:30s}  {e['rows_deleted']:>6} rows  cutoff={e['cutoff_date'][:10]}")
        sys.exit(0)

    run_scheduler()


if __name__ == "__main__":
    main()
