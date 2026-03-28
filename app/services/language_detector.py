"""
Language Detection Service for Narrative OS.

Detects the language of text content at ingestion time.
Used to:
  1. Tag events with their language code (ISO 639-1)
  2. Enable language-aware narrative clustering
  3. Route counter-narrative generation to the correct target language

Detection strategy:
  - Primary: langdetect library (fast, reliable for 55 languages)
  - Fallback: character n-gram heuristics (works without any dependencies)

Usage:
    from app.services.language_detector import detect_language, is_supported_language

    lang = detect_language("The government is hiding the truth about vaccines")
    # → "en"

    lang = detect_language("El gobierno está ocultando la verdad sobre las vacunas")
    # → "es"
"""

from __future__ import annotations

import re
from functools import lru_cache

from app.services.logger import get_logger

logger = get_logger("language_detector")

# Supported languages for counter-narrative generation
SUPPORTED_LANGUAGES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ar": "Arabic",
    "hi": "Hindi",
    "pt": "Portuguese",
    "ru": "Russian",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "it": "Italian",
    "tr": "Turkish",
    "pl": "Polish",
    "nl": "Dutch",
}

_MIN_TEXT_LENGTH = 20   # Don't attempt detection on very short strings


def detect_language(text: str, *, default: str = "en") -> str:
    """Detect the ISO 639-1 language code of the given text.

    Args:
        text: The text to analyse.
        default: Language code to return if detection fails.

    Returns:
        ISO 639-1 language code (e.g. "en", "es", "fr").
    """
    if not text or len(text.strip()) < _MIN_TEXT_LENGTH:
        return default

    # Try langdetect (fast, 55 languages)
    try:
        from langdetect import detect, LangDetectException
        lang = detect(text.strip()[:1000])
        if lang:
            return lang.lower()[:2]
    except ImportError:
        pass   # langdetect not installed — use fallback
    except Exception:
        pass

    # Fallback: simple script/character detection
    return _heuristic_detect(text, default)


def detect_language_batch(texts: list[str], *, default: str = "en") -> list[str]:
    """Detect language for a list of texts efficiently."""
    return [detect_language(t, default=default) for t in texts]


def is_supported_language(lang_code: str) -> bool:
    """Return True if we can generate counter-narratives in this language."""
    return lang_code.lower()[:2] in SUPPORTED_LANGUAGES


def get_language_name(lang_code: str) -> str:
    """Return the English name of a language code."""
    return SUPPORTED_LANGUAGES.get(lang_code.lower()[:2], lang_code.upper())


def build_translation_prompt_prefix(target_language: str) -> str:
    """Build a prompt prefix for LLM counter-narrative generation in a target language.

    Args:
        target_language: ISO 639-1 language code.

    Returns:
        A prompt prefix instructing the LLM to generate in the target language.
    """
    lang_name = get_language_name(target_language)
    if target_language == "en":
        return ""   # Default is English, no prefix needed
    return (
        f"Generate ALL content in {lang_name} ({target_language}). "
        f"Use natural, native-sounding {lang_name}. Do NOT translate literally. "
        f"Adapt idioms and phrasing for a {lang_name}-speaking audience.\n\n"
    )


# ── Heuristic fallback ────────────────────────────────────────────────────────

# Character set patterns for script detection
_ARABIC_PATTERN = re.compile(r'[\u0600-\u06FF\u0750-\u077F]+')
_CJK_PATTERN = re.compile(r'[\u4E00-\u9FFF\u3400-\u4DBF]+')
_CYRILLIC_PATTERN = re.compile(r'[\u0400-\u04FF]+')
_DEVANAGARI_PATTERN = re.compile(r'[\u0900-\u097F]+')
_HANGUL_PATTERN = re.compile(r'[\uAC00-\uD7AF]+')
_JAPANESE_PATTERN = re.compile(r'[\u3040-\u30FF]+')  # hiragana/katakana

# Common words for quick language identification (Latin script languages)
_WORD_SIGNATURES: dict[str, list[str]] = {
    "es": ["el", "la", "los", "las", "de", "que", "en", "por", "como", "una"],
    "fr": ["le", "la", "les", "de", "un", "une", "que", "est", "en", "pour"],
    "de": ["der", "die", "das", "und", "ist", "ein", "nicht", "ich", "von", "zu"],
    "pt": ["de", "o", "a", "os", "as", "um", "uma", "que", "em", "não"],
    "it": ["il", "la", "di", "che", "è", "un", "una", "per", "non", "nel"],
    "nl": ["de", "het", "van", "een", "in", "op", "zijn", "niet", "met", "voor"],
    "pl": ["się", "jest", "nie", "tak", "czy", "jak", "co", "ale", "za", "na"],
    "tr": ["bir", "bu", "ve", "ile", "de", "da", "için", "çok", "ne", "da"],
}


def _heuristic_detect(text: str, default: str) -> str:
    """Simple script-based language detection as a fallback."""
    sample = text[:500]

    if _ARABIC_PATTERN.search(sample):
        return "ar"
    if _DEVANAGARI_PATTERN.search(sample):
        return "hi"
    if _HANGUL_PATTERN.search(sample):
        return "ko"
    if _JAPANESE_PATTERN.search(sample):
        return "ja"
    if _CJK_PATTERN.search(sample):
        return "zh"
    if _CYRILLIC_PATTERN.search(sample):
        return "ru"

    # For Latin script: word frequency matching
    words = set(re.findall(r'\b[a-z]{2,}\b', sample.lower()))
    if not words:
        return default

    best_lang = default
    best_score = 0
    for lang, signature_words in _WORD_SIGNATURES.items():
        score = sum(1 for w in signature_words if w in words)
        if score > best_score:
            best_score = score
            best_lang = lang

    # Need at least 2 signature word matches to be confident
    return best_lang if best_score >= 2 else default
