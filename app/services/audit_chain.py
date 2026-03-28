"""Audit Chain — cryptographic hash chaining for tamper-evident audit logs.

Each audit record carries a chain_hash:

    chain_hash[N] = SHA-256( chain_hash[N-1] + "|" + record_fingerprint[N] )

where record_fingerprint is a deterministic digest of the record's immutable
content fields (not the row id or chain_hash itself).

The genesis record (first row) uses a well-known sentinel:
    GENESIS_HASH = SHA-256("NOS:audit:genesis:v1")

Tamper detection:
  - Any deletion of a row breaks continuity (N+1 references a missing N).
  - Any modification of a row's content changes its fingerprint and breaks the
    chain from that row forward.
  - Insertion of a row at position N shifts all subsequent chain_hashes.

Usage:
    # When writing a new audit record, call before INSERT:
    chain_hash = compute_next_chain_hash(table="policy_audit_log", record={...})

    # Periodic verification:
    result = verify_audit_chain(table="policy_audit_log")
    if not result.valid:
        alert(result.broken_at_id, result.reason)
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.services.logger import get_logger

logger = get_logger("audit_chain")

GENESIS_HASH = hashlib.sha256(b"NOS:audit:genesis:v1").hexdigest()

# Fields included in the fingerprint for each table (must be immutable post-insert)
_FINGERPRINT_FIELDS: dict[str, list[str]] = {
    "policy_audit_log": [
        "policy_id", "policy_type", "decision", "input_hash",
        "actor_id", "actor_role", "resource", "action",
        "reason", "tenant_id", "evaluated_at",
    ],
    "audit_events": [
        "actor_type", "actor_id", "role", "action",
        "status", "resource", "detail", "tenant_id", "created_at",
    ],
}


# ── Internal helpers ───────────────────────────────────────────────────────────

def _record_fingerprint(table: str, record: dict[str, Any]) -> str:
    """Deterministic SHA-256 of a record's immutable fields."""
    fields = _FINGERPRINT_FIELDS.get(table, sorted(record.keys()))
    ordered = {f: record.get(f) for f in fields}
    return hashlib.sha256(
        json.dumps(ordered, sort_keys=True, default=str).encode()
    ).hexdigest()


def _get_last_chain_hash(table: str) -> str:
    """Return the chain_hash of the most recently inserted row, or GENESIS_HASH."""
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()
        row = execute(
            conn,
            f"SELECT chain_hash FROM {table} ORDER BY id DESC LIMIT 1",
        ).fetchone()
        if not row:
            return GENESIS_HASH
        val = row[0] if isinstance(row, (list, tuple)) else row["chain_hash"]
        return val or GENESIS_HASH
    except Exception:
        return GENESIS_HASH


# ── Public API ─────────────────────────────────────────────────────────────────

def compute_next_chain_hash(table: str, record: dict[str, Any]) -> str:
    """Compute the chain_hash to embed in the next INSERT.

    Call this immediately before inserting the record, so the result reflects
    the actual last row at that moment. Under concurrent writes the chain may
    have gaps; for audit purposes this is acceptable — what matters is that
    each row's hash is bound to the content of its predecessor row.
    """
    prev_hash   = _get_last_chain_hash(table)
    fingerprint = _record_fingerprint(table, record)
    return hashlib.sha256(f"{prev_hash}|{fingerprint}".encode()).hexdigest()


@dataclass
class ChainVerificationResult:
    valid:        bool
    rows_checked: int
    broken_at_id: int | None  = None
    reason:       str          = ""


def verify_audit_chain(table: str, limit: int = 10_000) -> ChainVerificationResult:
    """Walk the audit chain and verify each hash links correctly to the previous.

    Returns ChainVerificationResult. Non-destructive — read-only.
    """
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()

        rows = execute(
            conn,
            f"SELECT * FROM {table} ORDER BY id ASC LIMIT {int(limit)}",
        ).fetchall()

        if not rows:
            return ChainVerificationResult(valid=True, rows_checked=0, reason="empty-table")

        # Resolve column names
        cursor = execute(conn, f"PRAGMA table_info({table})")
        col_names = [r[1] if isinstance(r, (list, tuple)) else r["name"]
                     for r in cursor.fetchall()]

        prev_hash = GENESIS_HASH
        for raw_row in rows:
            if isinstance(raw_row, dict):
                row = dict(raw_row)
            else:
                row = dict(zip(col_names, raw_row))

            row_id      = row.get("id")
            stored_hash = row.get("chain_hash")

            # Rows inserted before migration 0048 have no chain_hash — skip
            if not stored_hash:
                continue

            fingerprint   = _record_fingerprint(table, row)
            expected_hash = hashlib.sha256(f"{prev_hash}|{fingerprint}".encode()).hexdigest()

            if stored_hash != expected_hash:
                logger.warning(
                    "Audit chain BROKEN at id=%s table=%s stored=%s expected=%s",
                    row_id, table, stored_hash[:16], expected_hash[:16],
                )
                return ChainVerificationResult(
                    valid=False,
                    rows_checked=row_id or 0,
                    broken_at_id=row_id,
                    reason=f"hash-mismatch at id={row_id}",
                )
            prev_hash = stored_hash

        return ChainVerificationResult(valid=True, rows_checked=len(rows))

    except Exception as exc:
        logger.error("Audit chain verification error (table=%s): %s", table, exc)
        return ChainVerificationResult(
            valid=False, rows_checked=0, reason=f"verification-error:{exc}"
        )


def backfill_chain_hashes(table: str) -> int:
    """Backfill chain_hash for rows that predate migration 0048 (chain_hash IS NULL).

    Processes rows in id order, chaining from GENESIS_HASH forward through
    existing hashed rows and then through NULL rows.

    Returns the number of rows updated.
    """
    try:
        from app.storage.database import get_connection
        from app.storage.sql_backend import execute
        conn = get_connection()

        cursor = execute(conn, f"PRAGMA table_info({table})")
        col_names = [r[1] if isinstance(r, (list, tuple)) else r["name"]
                     for r in cursor.fetchall()]

        rows = execute(
            conn, f"SELECT * FROM {table} ORDER BY id ASC"
        ).fetchall()

        prev_hash = GENESIS_HASH
        updated   = 0

        for raw_row in rows:
            row = dict(zip(col_names, raw_row)) if not isinstance(raw_row, dict) else dict(raw_row)
            row_id      = row["id"]
            stored_hash = row.get("chain_hash")

            fingerprint   = _record_fingerprint(table, row)
            expected_hash = hashlib.sha256(f"{prev_hash}|{fingerprint}".encode()).hexdigest()

            if not stored_hash:
                execute(
                    conn,
                    f"UPDATE {table} SET chain_hash=? WHERE id=?",
                    (expected_hash, row_id),
                )
                updated += 1
                prev_hash = expected_hash
            else:
                # Keep existing hash as the chain anchor
                prev_hash = stored_hash

        conn.commit()
        logger.info("Backfilled %d chain_hash rows in table=%s", updated, table)
        return updated

    except Exception as exc:
        logger.error("Backfill chain_hash error (table=%s): %s", table, exc)
        return 0
