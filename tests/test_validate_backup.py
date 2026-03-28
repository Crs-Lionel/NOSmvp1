from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4


def _artifact_dir(name: str) -> Path:
    path = Path("tests_artifacts") / f"{name}_{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _seed_sqlite_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("CREATE TABLE narrative_events (event_id TEXT PRIMARY KEY)")
    cur.execute("CREATE TABLE generated_narratives (id INTEGER PRIMARY KEY, label TEXT)")
    cur.execute("CREATE TABLE generated_responses (id INTEGER PRIMARY KEY, narrative_id INTEGER)")
    cur.execute("CREATE TABLE actor_identities (id INTEGER PRIMARY KEY, canonical_name TEXT)")
    cur.execute("CREATE TABLE approval_audit (id INTEGER PRIMARY KEY, action TEXT)")
    cur.execute("INSERT INTO narrative_events (event_id) VALUES ('evt-1')")
    cur.execute("INSERT INTO generated_narratives (id, label) VALUES (1, 'Narrative')")
    cur.execute("INSERT INTO generated_responses (id, narrative_id) VALUES (1, 1)")
    cur.execute("INSERT INTO actor_identities (id, canonical_name) VALUES (1, 'alice')")
    cur.execute("INSERT INTO approval_audit (id, action) VALUES (1, 'approve')")
    conn.commit()
    conn.close()


def test_restore_and_validate_sqlite_passes():
    from scripts import validate_backup

    base_dir = _artifact_dir("validate_backup_restore")
    db_path = base_dir / "source.db"
    backup_dir = base_dir / "backups"
    _seed_sqlite_db(db_path)

    dump_file = validate_backup.dump_sqlite(str(db_path), backup_dir)
    result = validate_backup.restore_and_validate_sqlite(dump_file, str(db_path))

    assert result["passed"] is True
    assert result["mismatches"] == {}
    assert result["source_counts"]["narrative_events"] == 1
    assert result["restored_counts"]["generated_narratives"] == 1


def test_run_validation_validate_latest_uses_existing_dump(monkeypatch):
    from scripts import validate_backup

    base_dir = _artifact_dir("validate_backup_latest")
    db_path = base_dir / "source.db"
    _seed_sqlite_db(db_path)

    backup_dir = base_dir / "backups"
    log_path = base_dir / "backup_validation.jsonl"
    dump_file = validate_backup.dump_sqlite(str(db_path), backup_dir)

    class DummySettings:
        database_url = str(db_path)
        database_backend = "sqlite"
        database_path = db_path

    monkeypatch.setattr(validate_backup, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(validate_backup, "LOG_PATH", log_path)
    monkeypatch.setattr(validate_backup, "get_settings", lambda: DummySettings())

    assert validate_backup.run_validation(validate_latest=True) is True
    assert log_path.exists()
    assert dump_file.exists()


def test_log_result_writes_jsonl(monkeypatch):
    from scripts import validate_backup

    base_dir = _artifact_dir("validate_backup_log")
    log_path = base_dir / "backup_validation.jsonl"
    monkeypatch.setattr(validate_backup, "LOG_PATH", log_path)
    validate_backup._log_result({"dump_file": "backup.sql.gz", "passed": True})

    content = log_path.read_text(encoding="utf-8")
    assert "backup.sql.gz" in content
    assert "\"passed\": true" in content
