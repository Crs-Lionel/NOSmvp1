import importlib


def test_remove_duplicate_texts_uses_embedding_service(monkeypatch):
    import app.processors.deduplicate as deduplicate_module

    deduplicate_module = importlib.reload(deduplicate_module)

    monkeypatch.setattr(
        deduplicate_module,
        "embed_texts",
        lambda texts: [
            [1.0, 0.0],
            [1.0, 0.0],
            [0.0, 1.0],
        ],
    )

    cleaned = deduplicate_module.remove_duplicate_texts(
        ["same-a", "same-b", "different"]
    )

    assert cleaned == ["same-a", "different"]
