from pathlib import Path
from uuid import uuid4

from app.storage import database as database_module
from app.storage.narrative_ops_repository import (
    create_narrative_record,
    create_response_record,
    get_generated_narrative,
    list_generated_narratives,
    list_generated_responses,
    list_response_deployments,
)


def test_narrative_ops_repository_roundtrip(monkeypatch):
    base_dir = Path("tests_artifacts") / f"narrative_ops_{uuid4().hex}"
    base_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_PATH", str(base_dir / "test.db"))
    monkeypatch.setenv("LOG_DIR", str(base_dir / "logs"))

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    database_module.init_db()

    narrative_id = create_narrative_record(
        label="Narrative X",
        posts=["a", "b"],
        actors=["actor"],
        risk_level="LOW",
        velocity=1.2,
    )
    create_response_record(
        narrative_id=narrative_id,
        response_text="Response text",
    )

    narratives, narrative_total = list_generated_narratives()
    responses, response_total = list_generated_responses()
    deployments, deployment_total = list_response_deployments()

    assert narrative_total == 1
    assert response_total == 1
    assert deployment_total == 0
    assert narratives.iloc[0]["label"] == "Narrative X"
    assert responses.iloc[0]["narrative_id"] == narrative_id
    narrative = get_generated_narrative(narrative_id)
    assert narrative is not None
    assert narrative["label"] == "Narrative X"
    assert narrative["posts_json"] == ["a", "b"]
