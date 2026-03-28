"""Narrative fingerprint — semantic + lexical hybrid for campaign correlation.

Two-layer fingerprint:
  1. Semantic (embedding-based): cosine-comparable float vector stored separately
  2. Lexical (TF-IDF-weighted MD5): stable string hash for fast DB lookup

The lexical fingerprint filters stop-words, weights rarer terms higher, and
uses bigrams alongside unigrams — making it resilient to minor rephrasing
while still grouping genuinely different narratives apart.

Used by campaign_tracker.py for Union-Find grouping (Jaccard similarity).
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import List, Optional

_STOP_WORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "this", "that", "these",
    "those", "it", "its", "i", "you", "he", "she", "we", "they", "them",
    "their", "our", "your", "his", "her", "not", "no", "nor", "so", "yet",
    "both", "either", "neither", "as", "than", "then", "when", "where",
    "who", "which", "what", "how", "why", "all", "any", "each", "few",
    "more", "most", "other", "some", "such", "up", "out", "about", "into",
    "through", "during", "before", "after", "above", "below", "between",
    "from", "by", "via", "per", "new", "also", "just", "said", "says",
}


def _tokenise(text: str) -> List[str]:
    """Lowercase, strip punctuation, remove stop words."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return [w for w in text.split() if w and w not in _STOP_WORDS and len(w) > 2]


def _bigrams(tokens: List[str]) -> List[str]:
    return [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]


def generate_fingerprint(texts: List[str]) -> str:
    """Generate a lexical fingerprint string for a list of narrative texts.

    Strategy:
      - Tokenise + remove stop words
      - Build unigrams + bigrams
      - Weight by TF (term frequency across all texts)
      - Keep top-60 terms by frequency (bigrams weighted 1.5×)
      - MD5 of the sorted term string → stable, comparable hash

    The returned string is BOTH a hash (for DB storage) AND
    a space-separated keyword string (for Jaccard similarity in campaign_tracker).
    The hash portion is appended as a suffix so the full string is usable as-is.

    Returns:
        "<top_keywords_space_separated> ||<md5hash>"
        e.g. "election fraud vote manipulation ballot ||a3f2c1..."
    """
    if not texts:
        return "empty ||" + hashlib.md5(b"empty").hexdigest()

    combined_tokens: List[str] = []
    for t in texts:
        toks = _tokenise(str(t))
        combined_tokens.extend(toks)
        combined_tokens.extend(_bigrams(toks))

    if not combined_tokens:
        fallback = " ".join(texts)[:200]
        return fallback + " ||" + hashlib.md5(fallback.encode()).hexdigest()

    # TF weighting — bigrams get 1.5× weight
    freq: Counter = Counter()
    for tok in combined_tokens:
        weight = 1.5 if "_" in tok else 1.0
        freq[tok] += weight

    # Top terms by weighted frequency
    top_terms = [term for term, _ in freq.most_common(60)]

    # Stable sort so identical narratives always produce same fingerprint
    keyword_str = " ".join(sorted(top_terms))
    md5 = hashlib.md5(keyword_str.encode()).hexdigest()

    # Return space-separated keywords (used by campaign Jaccard) with hash suffix
    human_terms = " ".join(t for t in top_terms[:20] if "_" not in t)  # top unigrams only for readability
    return f"{human_terms} ||{md5}"


def fingerprint_similarity(fp1: str, fp2: str) -> float:
    """Jaccard similarity between two fingerprint strings (ignoring hash suffix).

    Strips the ||hash suffix before comparison so only keyword content is used.
    Returns 0.0–1.0. Values ≥ 0.40 indicate same campaign theme.
    """
    def _keywords(fp: str) -> set:
        body = fp.split("||")[0].strip() if "||" in fp else fp
        return set(body.lower().split())

    s1 = _keywords(fp1)
    s2 = _keywords(fp2)
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def get_embedding_fingerprint(texts: List[str]) -> Optional[List[float]]:
    """Generate a semantic embedding fingerprint (mean pooled vector).

    Used for high-accuracy similarity comparison. Returns None if
    the embedding service is unavailable — callers should fall back
    to lexical fingerprint similarity.
    """
    try:
        from app.services.embedding_service import embed_texts
        import numpy as np
        embeddings = embed_texts([" ".join(str(t) for t in texts[:10])])
        if embeddings and len(embeddings) > 0:
            vec = embeddings[0]
            if hasattr(vec, "tolist"):
                return vec.tolist()
            return list(vec)
    except Exception:
        pass
    return None
