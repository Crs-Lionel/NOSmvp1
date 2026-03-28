"""Actor detection — extracts PER/ORG/LOC entities from narrative text.

Uses a tiered fallback strategy:
  1. HuggingFace NER (dslim/bert-base-NER) — best accuracy, requires model download
  2. Entity extractor service (regex-based) — always available, no dependencies
  3. Empty list — safe no-op if everything else fails

The NER model is lazy-loaded on first use and cached. A missing/undownloaded
model does NOT crash the pipeline — it falls through to the regex fallback.
"""

from __future__ import annotations

import re
from typing import List

from app.services.logger import get_logger

logger = get_logger("actor_detector")

# Lazy-loaded NER pipeline — None until first successful load
_ner_pipeline = None
_ner_load_attempted = False


def _try_load_ner():
    """Attempt to load the HuggingFace NER model once. Caches result."""
    global _ner_pipeline, _ner_load_attempted
    if _ner_load_attempted:
        return _ner_pipeline
    _ner_load_attempted = True
    try:
        from transformers import pipeline as hf_pipeline
        _ner_pipeline = hf_pipeline(
            "ner",
            model="dslim/bert-base-NER",
            aggregation_strategy="simple",
        )
        logger.info("NER model loaded: dslim/bert-base-NER")
    except Exception as exc:
        logger.debug(
            "NER model unavailable (%s) — falling back to regex entity extraction", exc
        )
        _ner_pipeline = None
    return _ner_pipeline


def _regex_fallback(text: str) -> List[str]:
    """Regex-based actor extraction using the platform entity extractor."""
    try:
        from app.services.entity_extractor import extract_entities
        entities = extract_entities(text)
        return list({
            e.get("text", "")
            for e in (entities or [])
            if e.get("type") in ("PER", "ORG", "LOC", "GPE", "PERSON", "NORP")
            and e.get("text")
        })
    except Exception:
        pass

    # Last-resort: capitalised noun phrases (simple heuristic)
    tokens = re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b", text)
    # Filter out common sentence-starting false positives
    _STOP = {"The", "A", "An", "This", "That", "These", "Those", "In", "At", "On"}
    return list({t for t in tokens if t not in _STOP})[:20]


def detect_actors(text: str | list) -> List[str]:
    """Extract named actors (persons, organisations, locations) from text.

    Args:
        text: A string or list of strings (list is joined).

    Returns:
        Deduplicated list of actor strings. Empty list on failure.
    """
    if not text:
        return []

    if isinstance(text, list):
        text = " ".join(str(t) for t in text if t)

    if not text.strip():
        return []

    # Tier 1: HuggingFace NER
    ner = _try_load_ner()
    if ner is not None:
        try:
            entities = ner(text[:512])   # most models cap at 512 tokens
            actors = [
                e["word"]
                for e in (entities or [])
                if e.get("entity_group") in ("PER", "ORG", "LOC")
                and e.get("word", "").strip()
            ]
            return list(set(actors))
        except Exception as exc:
            logger.debug("NER inference failed: %s — using regex fallback", exc)

    # Tier 2: regex / entity extractor
    return _regex_fallback(text)
