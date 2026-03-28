import importlib


def test_run_api_initializes_db_before_start(monkeypatch):
    import scripts.run_api as run_api_module

    run_api_module = importlib.reload(run_api_module)
    calls = []

    monkeypatch.setattr(run_api_module, "validate_runtime_config", lambda require_openrouter=False: calls.append("validate"))
    monkeypatch.setattr(run_api_module, "init_db", lambda: calls.append("init_db"))
    monkeypatch.setattr(run_api_module.uvicorn, "run", lambda *args, **kwargs: calls.append("uvicorn"))

    run_api_module.run()

    assert calls == ["validate", "init_db", "uvicorn"]
