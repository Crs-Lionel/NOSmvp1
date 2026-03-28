def test_run_ingestion_executes_only_loadable_collectors(monkeypatch):
    from app.pipeline import ingestion_pipeline

    executed = []

    monkeypatch.setattr(
        ingestion_pipeline,
        "get_sources",
        lambda: [{"name": "alpha"}, {"name": "beta"}],
    )
    monkeypatch.setattr(
        ingestion_pipeline,
        "load_collector",
        lambda name: (lambda: executed.append(name)) if name == "alpha" else None,
    )

    class DummySettings:
        collector_max_workers = 1

    monkeypatch.setattr(ingestion_pipeline, "get_settings", lambda: DummySettings())

    ingestion_pipeline.run_ingestion()

    assert executed == ["alpha"]
