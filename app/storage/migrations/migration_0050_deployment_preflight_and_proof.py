"""Migration 0050 - deployment delivery proof storage.

Adds channel-specific delivery proof JSON to response_deployments so publish
metadata can be retained for audit, troubleshooting, and proof-of-delivery use.
"""


def apply(cursor) -> None:
    _add_col(cursor, "response_deployments", "delivery_proof_json", "TEXT")


def _add_col(cursor, table: str, column: str, ddl: str) -> None:
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    except Exception:
        pass
