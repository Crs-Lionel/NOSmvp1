"""Data retention repository.

Provides purge operations that delete rows older than the configured
DATA_RETENTION_DAYS window. Called by the purge worker on a schedule.
"""
from datetime import datetime, timedelta, timezone

from app.config.settings import get_settings
from app.services.logger import get_logger
from app.storage.database import get_connection
from app.storage.sql_backend import execute

logger = get_logger("retention_repository")


def _cutoff_iso() -> str:
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.data_retention_days)
    return cutoff.isoformat()


def purge_expired_events() -> int:
    """Delete narrative_events rows whose created_at is beyond retention window.

    Returns the number of rows deleted.
    """
    cutoff = _cutoff_iso()
    conn = get_connection()
    cur = conn.cursor()
    execute(cur, "DELETE FROM narrative_events WHERE created_at < ?", (cutoff,))
    deleted: int = cur.rowcount if cur.rowcount is not None else 0
    conn.commit()
    logger.info("purge_expired_events deleted=%d cutoff=%s", deleted, cutoff)
    return deleted


def purge_expired_dead_letters() -> int:
    """Delete dead_letter_queue rows beyond retention window.

    Returns the number of rows deleted.
    """
    cutoff = _cutoff_iso()
    conn = get_connection()
    cur = conn.cursor()
    try:
        execute(cur, "DELETE FROM dead_letter_queue WHERE created_at < ?", (cutoff,))
        deleted: int = cur.rowcount if cur.rowcount is not None else 0
        conn.commit()
    except Exception:
        deleted = 0
    logger.info("purge_expired_dead_letters deleted=%d cutoff=%s", deleted, cutoff)
    return deleted


def purge_old_audit_events() -> int:
    """Delete audit_log rows beyond retention window.

    Returns the number of rows deleted.
    """
    cutoff = _cutoff_iso()
    conn = get_connection()
    cur = conn.cursor()
    execute(cur, "DELETE FROM audit_log WHERE created_at < ?", (cutoff,))
    deleted: int = cur.rowcount if cur.rowcount is not None else 0
    conn.commit()
    logger.info("purge_old_audit_events deleted=%d cutoff=%s", deleted, cutoff)
    return deleted


def run_all_purges() -> dict[str, int]:
    """Run all retention purges and return a summary of rows deleted."""
    return {
        "narrative_events": purge_expired_events(),
        "dead_letter_queue": purge_expired_dead_letters(),
        "audit_log": purge_old_audit_events(),
    }
