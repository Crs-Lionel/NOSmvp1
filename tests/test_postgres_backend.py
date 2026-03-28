import importlib
import sys
import types


class FakeRow(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class FakeCursor:
    def __init__(self):
        self.executed = []
        self._fetchone = None

    def execute(self, query, params=()):
        self.executed.append((query, params))
        if "RETURNING id" in query:
            self._fetchone = FakeRow(id=7)
        elif "SELECT created_at" in query:
            self._fetchone = FakeRow(created_at="2026-01-01T00:00:00+00:00")
        elif "SELECT value FROM schema_meta" in query:
            self._fetchone = FakeRow(value="6")
        else:
            self._fetchone = FakeRow(count=1)
        return self

    def fetchone(self):
        return self._fetchone

    def fetchall(self):
        return []


class FakeConnection(FakeCursor):
    def cursor(self):
        return self

    def commit(self):
        return None

    def close(self):
        return None


def test_db_provider_uses_psycopg_for_postgres(monkeypatch):
    fake_connection = FakeConnection()
    fake_psycopg = types.SimpleNamespace(
        connect=lambda url, row_factory=None: fake_connection
    )
    fake_rows = types.SimpleNamespace(dict_row="dict_row")

    fake_pool = types.SimpleNamespace(
        getconn=lambda: fake_connection,
        putconn=lambda c: None,
        close=lambda: None,
    )
    fake_pool_cls = type("ConnectionPool", (), {
        "__init__": lambda self, **kw: None,
        "getconn": lambda self: fake_connection,
        "putconn": lambda self, c: None,
        "close": lambda self: None,
    })
    fake_psycopg_pool = types.SimpleNamespace(ConnectionPool=fake_pool_cls)

    monkeypatch.setenv("DATABASE_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/db")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.rows", fake_rows)
    monkeypatch.setitem(sys.modules, "psycopg_pool", fake_psycopg_pool)

    import app.storage.db_provider as db_provider_module

    db_provider_module = importlib.reload(db_provider_module)
    db_provider_module._pg_pool = None
    connection = db_provider_module.connect()

    assert connection is fake_connection


def test_postgres_insert_legacy_narrative_uses_returning_id(monkeypatch):
    fake_connection = FakeConnection()

    monkeypatch.setenv("DATABASE_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/db")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.storage.database as database_module

    database_module = importlib.reload(database_module)
    monkeypatch.setattr(database_module, "connect", lambda: fake_connection)
    database_module.conn = None

    inserted = {}

    def fake_insert_event(event):
        inserted.update(event)

    monkeypatch.setattr(database_module, "insert_event", fake_insert_event)

    database_module.insert_legacy_narrative(
        source="legacy-source",
        content="legacy-content",
        author="legacy-author",
        url="https://example.com",
    )

    assert any("RETURNING id" in query for query, _ in fake_connection.executed)
    assert inserted["legacy_narrative_id"] == 7
