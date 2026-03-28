import importlib


def test_render_query_rewrites_placeholders_for_postgres(monkeypatch):
    monkeypatch.setenv("DATABASE_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/db")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.sql_backend as sql_backend_module

    sql_backend_module = importlib.reload(sql_backend_module)

    query = "SELECT * FROM collector_runs WHERE status = ? AND finished_at >= ? LIMIT ?"
    assert sql_backend_module.render_query(query) == (
        "SELECT * FROM collector_runs WHERE status = %s AND finished_at >= %s LIMIT %s"
    )


def test_render_query_keeps_sqlite_placeholders(monkeypatch):
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.sql_backend as sql_backend_module

    sql_backend_module = importlib.reload(sql_backend_module)

    query = "SELECT * FROM collector_runs WHERE status = ? LIMIT ?"
    assert sql_backend_module.render_query(query) == query
