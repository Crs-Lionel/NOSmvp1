"""Migration 0048 — cryptographic audit log integrity (hash chaining).

Adds chain_hash columns to both audit log tables:
  - policy_audit_log: chain_hash = SHA-256(prev_chain_hash + record_fingerprint)
  - audit_events:     chain_hash = SHA-256(prev_chain_hash + record_fingerprint)

Each row's chain_hash cryptographically binds it to the previous row,
making the log tamper-evident: any deletion, insertion, or modification
of a historical record will break the hash chain from that point forward.

The genesis record (first row in each table) uses a well-known sentinel
as the "previous hash":
    GENESIS_HASH = SHA-256("NOS:audit:genesis")

Verification: walk the table in id order, re-compute each chain_hash,
and confirm it matches the stored value.
"""


def apply(cursor) -> None:
    # Add chain_hash column to policy_audit_log
    _add_col(cursor, "policy_audit_log", "chain_hash", "TEXT")
    _idx(cursor, "idx_pal_chain_hash", "policy_audit_log", "chain_hash")

    # Add chain_hash column to audit_events (pre-existing table from migration_0008)
    _add_col(cursor, "audit_events", "chain_hash", "TEXT")
    _idx(cursor, "idx_ae_chain_hash", "audit_events", "chain_hash")


def _add_col(cursor, table: str, col: str, col_type: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
    except Exception:
        pass  # Already exists


def _idx(cursor, name: str, table: str, cols: str) -> None:
    try:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
    except Exception:
        pass
