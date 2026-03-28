import importlib
import sqlite3
from pathlib import Path
from uuid import uuid4


def test_migration_runner_upgrades_schema(monkeypatch):
    base_dir = Path("tests_artifacts") / f"migrations_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)
    db_path = base_dir / "test.db"

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE narrative_events (
            event_id TEXT PRIMARY KEY,
            platform TEXT,
            source TEXT,
            community TEXT,
            author TEXT,
            title TEXT,
            content TEXT,
            url TEXT,
            created_at TIMESTAMP,
            language TEXT,
            metadata TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module
    database_module = importlib.reload(database_module)
    database_module.init_db()

    from app.storage.migrations.registry import LATEST_SCHEMA_VERSION

    row = database_module.cursor.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row[0] == str(LATEST_SCHEMA_VERSION)

    columns = database_module.cursor.execute(
        "PRAGMA table_info(narrative_events)"
    ).fetchall()
    column_names = {column[1] for column in columns}

    assert "analysis" in column_names
    assert "fingerprint" in column_names
    assert "legacy_narrative_id" in column_names

    run_history_columns = database_module.cursor.execute(
        "PRAGMA table_info(collector_runs)"
    ).fetchall()
    assert len(run_history_columns) > 0

    queue_columns = database_module.cursor.execute(
        "PRAGMA table_info(event_queue)"
    ).fetchall()
    assert len(queue_columns) > 0

    queue_column_names = {column[1] for column in queue_columns}
    assert "tenant_id" in queue_column_names

    ab_assignment_columns = database_module.cursor.execute(
        "PRAGMA table_info(ab_test_assignments)"
    ).fetchall()
    ab_assignment_column_names = {column[1] for column in ab_assignment_columns}
    assert "tenant_id" in ab_assignment_column_names

    nti_feedback_columns = database_module.cursor.execute(
        "PRAGMA table_info(nti_analyst_feedback)"
    ).fetchall()
    nti_feedback_column_names = {column[1] for column in nti_feedback_columns}
    assert "tenant_id" in nti_feedback_column_names

    nti_weight_columns = database_module.cursor.execute(
        "PRAGMA table_info(nti_weight_sets)"
    ).fetchall()
    nti_weight_column_names = {column[1] for column in nti_weight_columns}
    assert "tenant_id" in nti_weight_column_names

    framing_hint_columns = database_module.cursor.execute(
        "PRAGMA table_info(prompt_framing_hints)"
    ).fetchall()
    framing_hint_column_names = {column[1] for column in framing_hint_columns}
    assert "tenant_id" in framing_hint_column_names

    deployment_columns = database_module.cursor.execute(
        "PRAGMA table_info(response_deployments)"
    ).fetchall()
    deployment_column_names = {column[1] for column in deployment_columns}
    assert "idempotency_key" in deployment_column_names
    assert "delivery_proof_json" in deployment_column_names

    content_format_columns = database_module.cursor.execute(
        "PRAGMA table_info(content_formats)"
    ).fetchall()
    content_format_column_names = {column[1] for column in content_format_columns}
    assert "version" in content_format_column_names
    assert "edit_cycle_count" in content_format_column_names
    assert "generation_trace_json" in content_format_column_names
    assert "factual_review_status" in content_format_column_names
    assert "factual_review_notes" in content_format_column_names
    assert "strategy_id" in content_format_column_names

    response_run_columns = database_module.cursor.execute(
        "PRAGMA table_info(response_runs)"
    ).fetchall()
    response_run_column_names = {column[1] for column in response_run_columns}
    assert "research_pack_json" in response_run_column_names
    assert "current_stage" in response_run_column_names
    assert "run_status" in response_run_column_names

    response_run_stage_columns = database_module.cursor.execute(
        "PRAGMA table_info(response_run_stages)"
    ).fetchall()
    response_run_stage_column_names = {column[1] for column in response_run_stage_columns}
    assert "run_id" in response_run_stage_column_names
    assert "evaluation_json" in response_run_stage_column_names
    assert "diagnosis_json" in response_run_stage_column_names

    response_run_component_columns = database_module.cursor.execute(
        "PRAGMA table_info(response_run_components)"
    ).fetchall()
    response_run_component_column_names = {column[1] for column in response_run_component_columns}
    assert "run_id" in response_run_component_column_names
    assert "component_type" in response_run_component_column_names
    assert "score_json" in response_run_component_column_names
    assert "failure_reasons_json" in response_run_component_column_names
