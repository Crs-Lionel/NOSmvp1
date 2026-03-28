"""Migration 0051 - Response governance metadata."""


def apply(cursor) -> None:
    governance_columns = [
        ("generation_trace_json", "TEXT"),
        ("factual_review_status", "TEXT NOT NULL DEFAULT 'PENDING_REVIEW'"),
        ("factual_review_notes", "TEXT"),
        ("strategy_id", "TEXT"),
    ]

    for column_name, column_type in governance_columns:
        try:
            cursor.execute(
                f"ALTER TABLE content_formats ADD COLUMN {column_name} {column_type}"
            )
        except Exception:
            pass
