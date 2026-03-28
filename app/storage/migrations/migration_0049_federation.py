"""Migration 0049 — Federation Governance Layer (Phase 5C).

federation_peers:        Trusted node registry. Every node that this instance
                         exchanges signals with must have a peer record.
                         Trust tier is enforced before any exchange.

federation_handshakes:   Immutable audit log of every handshake attempt
                         (successful or failed). Certificate exchange record.

federation_signals_log:  Immutable audit log of every signal received or sent
                         across federation boundaries. Raw content is NEVER stored.
"""


def apply(cursor) -> None:
    # ── Federation peer registry ───────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS federation_peers (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id               TEXT NOT NULL UNIQUE,
            node_name             TEXT,
            federation_endpoint   TEXT NOT NULL,
            cert_pem              TEXT,
            trust_tier            INTEGER NOT NULL DEFAULT 1,
            status                TEXT NOT NULL DEFAULT 'pending',
            allowed_signal_types  TEXT NOT NULL DEFAULT 'NTI_SCORE,ACTOR_RISK,NARRATIVE_FINGERPRINT',
            handshake_count       INTEGER NOT NULL DEFAULT 0,
            last_handshake_at     TEXT,
            last_signal_at        TEXT,
            registered_at         TEXT NOT NULL,
            tenant_id             TEXT NOT NULL DEFAULT 'default',
            metadata              TEXT
        )
    """)
    _idx(cursor, "idx_fp_node_id",    "federation_peers", "node_id")
    _idx(cursor, "idx_fp_tier",       "federation_peers", "trust_tier, status")
    _idx(cursor, "idx_fp_tenant",     "federation_peers", "tenant_id, status")

    # ── Handshake audit log (append-only) ─────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS federation_handshakes (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            handshake_id      TEXT NOT NULL UNIQUE,
            initiator_node_id TEXT NOT NULL,
            responder_node_id TEXT NOT NULL,
            direction         TEXT NOT NULL DEFAULT 'outbound',
            status            TEXT NOT NULL DEFAULT 'pending',
            negotiated_tier   INTEGER,
            cert_exchanged    INTEGER NOT NULL DEFAULT 0,
            error_detail      TEXT,
            tenant_id         TEXT NOT NULL DEFAULT 'default',
            initiated_at      TEXT NOT NULL,
            completed_at      TEXT
        )
    """)
    _idx(cursor, "idx_fh_nodes",    "federation_handshakes", "initiator_node_id, responder_node_id")
    _idx(cursor, "idx_fh_status",   "federation_handshakes", "status, initiated_at DESC")

    # ── Federation signals audit log (append-only, no raw content) ────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS federation_signals_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_id       TEXT NOT NULL UNIQUE,
            signal_type     TEXT NOT NULL,
            direction       TEXT NOT NULL DEFAULT 'inbound',
            peer_node_id    TEXT NOT NULL,
            narrative_id    TEXT,
            score           REAL,
            confidence      REAL,
            resolution      TEXT,
            trust_tier      INTEGER,
            accepted        INTEGER NOT NULL DEFAULT 1,
            reject_reason   TEXT,
            tenant_id       TEXT NOT NULL DEFAULT 'default',
            logged_at       TEXT NOT NULL
        )
    """)
    _idx(cursor, "idx_fsl_peer",    "federation_signals_log", "peer_node_id, logged_at DESC")
    _idx(cursor, "idx_fsl_type",    "federation_signals_log", "signal_type, direction")
    _idx(cursor, "idx_fsl_tenant",  "federation_signals_log", "tenant_id, logged_at DESC")


def _idx(cursor, name: str, table: str, cols: str) -> None:
    try:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
    except Exception:
        pass
