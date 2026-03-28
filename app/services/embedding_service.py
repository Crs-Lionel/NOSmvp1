import hashlib
import math
import os
import threading

from app.config.settings import get_settings
from app.services.logger import get_logger


logger = get_logger("embedding_service")
_model = None
_model_lock = threading.Lock()


def _hash_embedding(text, dimensions=384):
    if text is None:
        return None

    values = []
    for index in range(dimensions):
        digest = hashlib.sha256(f"{text}:{index}".encode("utf-8")).digest()
        raw_value = int.from_bytes(digest[:4], "big") / 4294967295.0
        values.append((raw_value * 2.0) - 1.0)

    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]


def _load_model():
    global _model

    if _model is not None:
        return _model

    with _model_lock:
        if _model is not None:
            return _model

        settings = get_settings()
        model_name = settings.embedding_model_path or settings.embedding_model_name

        if settings.embedding_offline:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

        try:
            from sentence_transformers import SentenceTransformer

            _model = SentenceTransformer(model_name)
            return _model
        except Exception:
            if settings.embedding_fallback_mode == "hash":
                logger.warning(
                    "Falling back to deterministic hash embeddings because the embedding model could not be loaded"
                )
                _model = False
                return _model
            raise


def semantic_embeddings_active() -> bool:
    return _load_model() is not False


def embed_text(text):
    if text is None:
        return None

    model = _load_model()
    if model is False:
        return _hash_embedding(text)

    embedding = model.encode(text)

    return embedding.tolist()


def embed_texts(texts):
    if texts is None or len(texts) == 0:
        return []

    model = _load_model()
    if model is False:
        return [_hash_embedding(text) for text in texts]

    embeddings = model.encode(texts)

    return embeddings.tolist()
