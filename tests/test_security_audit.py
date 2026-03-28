import json


def test_security_audit_reports_placeholder_key(monkeypatch, capsys):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")

    from scripts import security_audit
    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()

    security_audit.run_security_audit()

    output = json.loads(capsys.readouterr().out)
    assert output["env_file_present"] in {True, False}
    assert any(
        item["type"] in {"secret_config", "secret_pattern"}
        for item in output["findings"]
    )
