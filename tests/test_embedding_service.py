import importlib


def test_embed_text_falls_back_to_hash(monkeypatch):
    monkeypatch.setenv("EMBEDDING_FALLBACK_MODE", "hash")
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "broken-model")

    from app.config import settings as settings_module

    settings_module.get_settings.cache_clear()
    importlib.reload(settings_module)

    import app.services.embedding_service as embedding_module
    embedding_module = importlib.reload(embedding_module)

    monkeypatch.setattr(embedding_module, "_load_model", lambda: False)

    vector = embedding_module.embed_text("hello world")

    assert isinstance(vector, list)
    assert len(vector) == 384
    assert abs(sum(value * value for value in vector) - 1.0) < 1e-6
