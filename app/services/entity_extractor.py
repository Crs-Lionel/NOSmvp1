"""Entity extractor — spaCy NER with regex fallback.

Extracts named entities (PERSON, ORG, GPE, LOC, EVENT) from text.
spaCy is used when available; if not installed or the model is missing,
a regex-based fallback extracts capitalised proper-noun clusters.

Entity types mapped to a normalised set:
    PERSON  — individuals
    ORG     — organisations, companies, political parties, agencies
    GPE     — geopolitical entities (countries, cities, states)
    LOC     — physical locations (rivers, mountains, regions)
    EVENT   — named events (wars, elections, summits)
    MISC    — anything else worth flagging

Usage::

    from app.services.entity_extractor import extract_entities

    entities = extract_entities("Modi met Xi Jinping at the G20 summit in Delhi.")
    # [{"text": "Modi", "type": "PERSON", ...}, ...]
"""

import hashlib
import re
from typing import List, Dict, Any, Optional

from app.config.settings import get_settings
from app.services.logger import get_logger

logger = get_logger("entity_extractor")

# ---------------------------------------------------------------------------
# spaCy loader — lazy, singleton
# ---------------------------------------------------------------------------
_nlp = None
_nlp_loaded = False


def _get_nlp():
    global _nlp, _nlp_loaded
    if _nlp_loaded:
        return _nlp
    _nlp_loaded = True
    settings = get_settings()
    if not settings.ontology_enabled:
        return None
    try:
        import spacy  # noqa: F401
        model = settings.ontology_spacy_model
        _nlp = spacy.load(model)
        logger.info("spaCy model '%s' loaded for entity extraction", model)
    except ImportError:
        logger.info("spaCy not installed — using regex entity fallback")
    except OSError:
        logger.info(
            "spaCy model not found — run: python -m spacy download %s",
            settings.ontology_spacy_model,
        )
    return _nlp


# ---------------------------------------------------------------------------
# Regex fallback — capitalised proper-noun clusters
# ---------------------------------------------------------------------------
_PROPER_NOUN_RE = re.compile(
    r"\b([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){0,3})\b"
)

# Known entity type hints for the regex fallback
_COUNTRY_HINTS = {
    "India", "Pakistan", "China", "Russia", "Ukraine", "USA", "UK", "Iran",
    "Israel", "France", "Germany", "Japan", "Bangladesh", "Nepal", "Sri Lanka",
    "Afghanistan", "Myanmar", "Indonesia", "Brazil", "Turkey", "Saudi Arabia",
}
_ORG_SUFFIXES = {
    "Ministry", "Department", "Agency", "Commission", "Council", "Parliament",
    "Congress", "Senate", "NATO", "UN", "WHO", "IMF", "World Bank",
}


def _regex_extract(text: str) -> List[Dict[str, Any]]:
    entities = []
    seen = set()
    for match in _PROPER_NOUN_RE.finditer(text):
        phrase = match.group(1).strip()
        if phrase.lower() in seen or len(phrase) < 3:
            continue
        seen.add(phrase.lower())
        if phrase in _COUNTRY_HINTS:
            etype = "GPE"
        elif any(phrase.startswith(s) for s in _ORG_SUFFIXES):
            etype = "ORG"
        else:
            etype = "MISC"
        entities.append({
            "text": phrase,
            "type": etype,
            "start": match.start(),
            "end": match.end(),
            "source": "regex",
        })
    return entities


# ---------------------------------------------------------------------------
# spaCy extractor
# ---------------------------------------------------------------------------
_SPACY_TYPE_MAP = {
    "PERSON": "PERSON",
    "PER": "PERSON",
    "ORG": "ORG",
    "GPE": "GPE",
    "LOC": "LOC",
    "LOCATION": "LOC",
    "EVENT": "EVENT",
    "FAC": "LOC",
    "NORP": "ORG",     # nationalities / political groups → ORG
}
_IGNORED_TYPES = {"DATE", "TIME", "PERCENT", "MONEY", "QUANTITY", "ORDINAL", "CARDINAL"}


def _spacy_extract(text: str, nlp) -> List[Dict[str, Any]]:
    doc = nlp(text[:10_000])   # cap to avoid memory issues
    entities = []
    seen = set()
    for ent in doc.ents:
        if ent.label_ in _IGNORED_TYPES:
            continue
        etype = _SPACY_TYPE_MAP.get(ent.label_, "MISC")
        key = (ent.text.strip().lower(), etype)
        if key in seen:
            continue
        seen.add(key)
        entities.append({
            "text": ent.text.strip(),
            "type": etype,
            "start": ent.start_char,
            "end": ent.end_char,
            "source": "spacy",
        })
    return entities


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def entity_id(text: str, entity_type: str) -> str:
    """Stable ID for an entity — hash of (type, normalised_text)."""
    normalised = text.strip().lower()
    raw = f"{entity_type}:{normalised}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def extract_entities(text: str) -> List[Dict[str, Any]]:
    """Return list of entity dicts extracted from *text*.

    Each dict has: text, type, start, end, source, id, name_normalized.
    Returns [] if ontology is disabled or text is empty.
    """
    if not text or not text.strip():
        return []

    settings = get_settings()
    if not settings.ontology_enabled:
        return []

    nlp = _get_nlp()
    raw = _spacy_extract(text, nlp) if nlp is not None else _regex_extract(text)

    for ent in raw:
        ent["id"] = entity_id(ent["text"], ent["type"])
        ent["name_normalized"] = ent["text"].strip().lower()

    return raw
