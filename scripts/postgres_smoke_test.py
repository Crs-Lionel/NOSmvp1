import json
import os
import sys
from datetime import datetime, timezone
from uuid import uuid4

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import validate_runtime_config
from app.storage.database import get_connection, init_db, insert_event


def main():
    settings = validate_runtime_config(
        require_openrouter=False,
        require_dashboard_credentials=False,
    )
    if settings.database_backend != "postgres":
        raise RuntimeError(
            "postgres_smoke_test.py requires DATABASE_BACKEND=postgres."
        )

    init_db()
    event_id = f"pg-smoke-{uuid4().hex}"
    insert_event(
        {
            "event_id": event_id,
            "fingerprint": f"fp-{event_id}",
            "platform": "smoke",
            "source": "postgres-smoke-test",
            "community": "verification",
            "author": "codex",
            "title": "Postgres smoke test",
            "content": "Verifying Postgres backend write/read path",
            "url": None,
            "created_at": datetime.now(timezone.utc),
            "language": "en",
            "analysis": '{"status":"ok"}',
            "metadata": {"smoke_test": True},
        }
    )

    conn = get_connection()
    row = conn.execute(
        "SELECT event_id, source, analysis FROM narrative_events WHERE event_id = %s",
        (event_id,),
    ).fetchone()

    print(
        json.dumps(
            {
                "database_backend": settings.database_backend,
                "database_url_configured": bool(settings.database_url),
                "inserted_event_id": row["event_id"],
                "source": row["source"],
                "analysis": row["analysis"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
