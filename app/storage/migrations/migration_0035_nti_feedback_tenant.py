"""Migration 0035 - Tenant isolation for NTI analyst feedback."""

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def apply(cursor) -> None:
    try:
        rows = cursor.execute("PRAGMA table_info(nti_analyst_feedback)").fetchall()
        exists = any(row[1] == "tenant_id" for row in rows)
        if not exists:
            cursor.execute(
                f"ALTER TABLE nti_analyst_feedback ADD COLUMN tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
            )
    except Exception:
        try:
            cursor.execute(
                f"ALTER TABLE nti_analyst_feedback ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT '{DEFAULT_TENANT_ID}'"
            )
        except Exception:
            pass

    try:
        cursor.execute(
            "UPDATE nti_analyst_feedback SET tenant_id = ? WHERE tenant_id IS NULL OR tenant_id = ''",
            (DEFAULT_TENANT_ID,),
        )
    except Exception:
        pass

    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_nti_feedback_tenant ON nti_analyst_feedback (tenant_id)"
        )
    except Exception:
        pass
