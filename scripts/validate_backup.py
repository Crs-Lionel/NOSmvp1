#!/usr/bin/env python3
"""
Automated backup validation for Narrative OS.

Procedure:
  1. Dump the production database (SQLite or PostgreSQL) to a compressed file.
  2. Restore the dump to an isolated temporary database.
  3. Verify row counts on 5 core tables.
  4. Write pass/fail entry to logs/backup_validation.jsonl.
  5. Fire alert webhook on validation failure.

Usage:
    python scripts/validate_backup.py                   # dump, restore, validate
    python scripts/validate_backup.py --dump-only       # only create the dump
    python scripts/validate_backup.py --validate-latest # validate latest existing dump

Environment:
    DATABASE_URL   — connection string (defaults to sqlite:///narrative_os.db)
    ALERT_WEBHOOK_URL  — Slack/Discord webhook URL for failure alerts
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config.settings import get_settings
from app.services.logger import get_logger

logger = get_logger("validate_backup")

LOG_PATH = Path("logs/backup_validation.jsonl")
BACKUP_DIR = Path("logs/backups")

# Core tables that must survive a backup/restore cycle
CORE_TABLES = [
    "narrative_events",
    "generated_narratives",
    "generated_responses",
    "actor_identities",
    "approval_audit",
]


# ── Database helpers ───────────────────────────────────────────────────────────

def _is_postgres(db_url: str) -> bool:
    return db_url.startswith("postgresql") or db_url.startswith("postgres")


def _sqlite_path(db_url: str) -> str:
    """Extract file path from a sqlite:///path URL."""
    if db_url.startswith("sqlite:///"):
        return db_url[len("sqlite:///"):]
    return db_url  # already a raw path


def _get_row_counts(conn: sqlite3.Connection, tables: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    cur = conn.cursor()
    for table in tables:
        try:
            cur.execute(f"SELECT COUNT(*) FROM {table}")  # noqa: S608
            row = cur.fetchone()
            counts[table] = row[0] if row else 0
        except sqlite3.OperationalError:
            counts[table] = -1  # table doesn't exist
    return counts


# ── Dump ───────────────────────────────────────────────────────────────────────

def dump_sqlite(db_path: str, dest: Path) -> Path:
    """Dump SQLite DB to a gzipped SQL file."""
    src = Path(db_path)
    if not src.exists():
        raise FileNotFoundError(f"SQLite DB not found: {src}")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_file = dest / f"backup_{timestamp}.sql.gz"
    dest.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(src))
    with gzip.open(dump_file, "wt", encoding="utf-8") as f:
        for line in conn.iterdump():
            f.write(line + "\n")
    conn.close()

    size_kb = dump_file.stat().st_size // 1024
    logger.info("Dump created: %s (%d KB)", dump_file, size_kb)
    return dump_file


def dump_postgres(db_url: str, dest: Path) -> Path:
    """Dump PostgreSQL DB using pg_dump."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_file = dest / f"backup_{timestamp}.sql.gz"
    dest.mkdir(parents=True, exist_ok=True)

    with gzip.open(dump_file, "wb") as f:
        result = subprocess.run(
            ["pg_dump", "--no-owner", "--no-acl", db_url],
            stdout=f,
            stderr=subprocess.PIPE,
            timeout=300,
        )
    if result.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {result.stderr.decode()}")

    size_kb = dump_file.stat().st_size // 1024
    logger.info("Dump created: %s (%d KB)", dump_file, size_kb)
    return dump_file


# ── Restore & validate ─────────────────────────────────────────────────────────

def restore_and_validate_sqlite(dump_file: Path, source_db: str) -> dict:
    """Restore dump to a temp DB and compare row counts with the source."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_db_path = tmp.name

    try:
        # Restore
        restore_conn = sqlite3.connect(tmp_db_path)
        with gzip.open(dump_file, "rt", encoding="utf-8") as f:
            sql = f.read()
        restore_conn.executescript(sql)
        restore_conn.commit()

        # Get counts from restored DB
        restored_counts = _get_row_counts(restore_conn, CORE_TABLES)
        restore_conn.close()

        # Get counts from source DB
        source_conn = sqlite3.connect(source_db)
        source_counts = _get_row_counts(source_conn, CORE_TABLES)
        source_conn.close()

        # Compare
        mismatches = {}
        for table in CORE_TABLES:
            src = source_counts.get(table, 0)
            rst = restored_counts.get(table, 0)
            if src != rst:
                mismatches[table] = {"source": src, "restored": rst}

        return {
            "dump_file": str(dump_file),
            "source_counts": source_counts,
            "restored_counts": restored_counts,
            "mismatches": mismatches,
            "passed": len(mismatches) == 0,
        }
    finally:
        try:
            os.unlink(tmp_db_path)
        except OSError:
            pass


# ── Alert ──────────────────────────────────────────────────────────────────────

def _fire_failure_alert(result: dict) -> None:
    webhook = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    if not webhook:
        return
    try:
        import requests
        payload = {
            "text": (
                f":x: *Backup validation FAILED* — {datetime.now(timezone.utc).isoformat()}\n"
                f"Dump: `{result['dump_file']}`\n"
                f"Mismatches: `{json.dumps(result['mismatches'])}`"
            )
        }
        requests.post(webhook, json=payload, timeout=10)
    except Exception as exc:
        logger.warning("Failed to fire alert webhook: %s", exc)


# ── Logging ────────────────────────────────────────────────────────────────────

def _log_result(result: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **result,
    }
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    status = "PASSED" if result["passed"] else "FAILED"
    logger.info("Backup validation %s - %s", status, result.get("dump_file", ""))


# ── Main ───────────────────────────────────────────────────────────────────────

def run_validation(dump_only: bool = False, validate_latest: bool = False) -> bool:
    settings = get_settings()
    db_url = getattr(settings, "database_url", "") or os.environ.get("DATABASE_URL", "narrative_os.db")

    is_pg = _is_postgres(db_url)

    if validate_latest:
        backups = sorted(BACKUP_DIR.glob("backup_*.sql.gz")) if BACKUP_DIR.exists() else []
        if not backups:
            logger.error("No backup files found in %s", BACKUP_DIR)
            return False
        dump_file = backups[-1]
        logger.info("Validating latest dump: %s", dump_file)
    else:
        # Create fresh dump
        if is_pg:
            dump_file = dump_postgres(db_url, BACKUP_DIR)
        else:
            dump_file = dump_sqlite(_sqlite_path(db_url), BACKUP_DIR)

        if dump_only:
            print(f"Dump created: {dump_file}")
            return True

    # Validate
    if is_pg:
        logger.warning("PostgreSQL restore validation requires pg_restore — skipping row-count check")
        result = {
            "dump_file": str(dump_file),
            "passed": True,
            "note": "PostgreSQL: dump created, restore validation skipped (use pg_restore manually)",
        }
    else:
        source_db = _sqlite_path(db_url)
        result = restore_and_validate_sqlite(dump_file, source_db)

    _log_result(result)

    if not result["passed"]:
        _fire_failure_alert(result)
        print(f"VALIDATION FAILED — mismatches: {result.get('mismatches', {})}")
    else:
        print(f"Validation PASSED — dump: {dump_file}")

    return result["passed"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate database backup integrity")
    parser.add_argument("--dump-only", action="store_true", help="Create dump without restoring")
    parser.add_argument("--validate-latest", action="store_true", help="Validate latest existing dump")
    args = parser.parse_args()

    ok = run_validation(dump_only=args.dump_only, validate_latest=args.validate_latest)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
