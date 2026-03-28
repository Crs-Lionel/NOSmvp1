def test_health_check_runs_with_stubbed_dependencies(monkeypatch, capsys):
    from scripts import health_check

    class DummySettings:
        database_path = "health.db"
        log_dir = "logs"
        openrouter_api_key = ""
        hf_token = ""

    class DummyConnection:
        def execute(self, _query):
            return 1

        def close(self):
            return None

    monkeypatch.setattr(
        health_check,
        "validate_runtime_config",
        lambda require_openrouter=False, require_dashboard_credentials=True: DummySettings(),
    )
    monkeypatch.setattr(health_check, "init_db", lambda: None)
    monkeypatch.setattr(health_check.sqlite3, "connect", lambda _path: DummyConnection())
    monkeypatch.setattr(health_check, "get_sources", lambda: [{"name": "rss"}])
    monkeypatch.setattr(health_check, "load_collector", lambda name: object())

    import types
    embedding_module = types.ModuleType("app.services.embedding_service")
    embedding_module.embed_text = lambda text: [0.1, 0.2, 0.3]
    monkeypatch.setitem(__import__("sys").modules, "app.services.embedding_service", embedding_module)

    health_check.run_health_check()

    output = capsys.readouterr().out
    assert '"ok": true' in output
    assert '"loadable": true' in output
