"""Linguistic sophistication detector — paraphrase detection beyond cosine similarity.

Coordinated inauthentic behaviour often uses *sophisticated paraphrasing*:
the same disinformation talking points are deliberately reworded to evade
simple similarity filters.  A cosine similarity of 0.92 on dense embeddings
detects near-identical semantics but misses:

  1. Claim-preserving lexical substitution  — "Modi hides data" → "PM conceals statistics"
  2. Structural inversion                   — active ↔ passive voice
  3. Same named entities, different framing — same numbers / places / actors, new wrapper

This module provides a second-pass similarity layer that operates on
*linguistic fingerprints* rather than dense embeddings.

Algorithm
---------
1. Extract a ``LinguisticSignature`` from each event text:
   - Named entities (proper nouns, numbers, dates, country/org names)
   - Key content-word bigrams (stopword-filtered)
   - Predicate patterns (subject-verb-object approximation via regex)
   - Lexical diversity (type-token ratio)

2. Compare signatures pair-wise:
   - Entity Jaccard        — how many named entities are shared?
   - Bigram Jaccard        — how many content bigrams are shared?
   - Predicate overlap     — same claim subjects / verbs?
   - Combined paraphrase score (0.0 – 1.0)

3. ``detect_sophisticated_paraphrases(events)`` — returns scored pairs where
   semantic similarity is HIGH (common claims) despite LOW cosine similarity
   (different wording), i.e. the "paraphrase gap".

Public API
----------
    from app.intelligence.linguistic_sophistication import detect_sophisticated_paraphrases

    results = detect_sophisticated_paraphrases(events)
    # returns list of (event_id_a, event_id_b, paraphrase_score, signals)
"""

from __future__ import annotations

import re
import string
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from app.services.logger import get_logger

logger = get_logger("linguistic_sophistication")

# ── Stopword set (English) ──────────────────────────────────────────────────
_STOPWORDS: FrozenSet[str] = frozenset(
    "a an the is are was were be been being have has had do does did "
    "will would could should may might shall can "
    "i me my we our you your he she it his her its they them their "
    "this that these those and or but if in on at to of for from with "
    "by about into through during before after above below between "
    "not no nor so as than then up out just also only both all any "
    "which who whom whose when where why how what said says say "
    "there here more most some such than too very each every many same "
    "against under over own while since until though although "
    "s t re ve ll d m o".split()
)

# ── Named entity hints ──────────────────────────────────────────────────────
# Country names and common geopolitical entities — quick lookup
_GEO_ENTITIES: FrozenSet[str] = frozenset(
    "india pakistan china russia usa uk ukraine israel iran saudi nato "
    "kashmir taiwan hong kong crimea myanmar afghanistan iraq syria "
    "europe america africa asia beijing moscow washington delhi london "
    "un nato eu imf wto who cia fbi nsa modi xi putin biden zelensky "
    "bjp congress rss army navy parliament supreme court".split()
)

# Regex patterns for entity extraction
_PROPER_NOUN_RE = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*\b")
_NUMBER_RE      = re.compile(r"\b\d[\d,\.]+(?:%|bn|mn|cr|lakh|billion|million|trillion|thousand)?\b", re.I)
_DATE_RE        = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*\d{0,4}\b", re.I)
_PERCENT_RE     = re.compile(r"\b\d+(?:\.\d+)?%\b")


@dataclass
class LinguisticSignature:
    """Compact fingerprint of a text's key semantic content."""
    text_len:         int
    entities:         FrozenSet[str]        # proper nouns + geo entities
    numbers:          FrozenSet[str]        # numeric claims (%, figures)
    content_unigrams: FrozenSet[str]        # non-stopword single tokens
    content_bigrams:  FrozenSet[Tuple[str, str]]  # non-stopword 2-grams
    lexical_diversity: float               # type-token ratio (0-1)
    claim_vectors:    List[Tuple[str, str]] # (subject_head, verb_head) pairs


def _tokenize(text: str) -> List[str]:
    """Lowercase, punctuation-strip, split."""
    text = text.lower()
    text = text.translate(str.maketrans("", "", string.punctuation))
    return [t for t in text.split() if len(t) > 1]


def _content_tokens(tokens: List[str]) -> List[str]:
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 2]


def _extract_entities(text: str) -> FrozenSet[str]:
    entities: set = set()

    # Proper nouns via capitalization pattern
    for match in _PROPER_NOUN_RE.finditer(text):
        entities.add(match.group(0).lower())

    # Geo/political entities from lookup
    lower = text.lower()
    for geo in _GEO_ENTITIES:
        if re.search(r"\b" + re.escape(geo) + r"\b", lower):
            entities.add(geo)

    return frozenset(entities)


def _extract_numbers(text: str) -> FrozenSet[str]:
    numbers: set = set()
    for pat in (_NUMBER_RE, _PERCENT_RE, _DATE_RE):
        for m in pat.finditer(text):
            numbers.add(m.group(0).lower().replace(",", ""))
    return frozenset(numbers)


def _extract_claim_vectors(tokens: List[str], content: List[str]) -> List[Tuple[str, str]]:
    """Approximate (subject, predicate) pairs without a full dependency parser.

    Uses a simple heuristic: scan for known action verbs and take the
    nearest preceding content noun as the subject head.
    """
    action_verbs = {
        "hides", "conceals", "claims", "says", "accuses", "blames", "warns",
        "attacks", "kills", "arrests", "protests", "demands", "collapses",
        "rises", "falls", "grows", "declines", "increases", "decreases",
        "wins", "loses", "invades", "withdraws", "threatens", "launches",
        "denies", "confirms", "reveals", "exposes", "leaked", "leaked",
        "manipulates", "falsifies", "spreads", "amplifies", "suppresses",
        "controls", "dominates", "occupies", "surrenders", "violates",
        "fails", "succeeds", "improves", "worsens", "cuts", "raises",
    }
    pairs = []
    for i, tok in enumerate(tokens):
        if tok in action_verbs:
            # Look back for a content noun
            subj = None
            for j in range(i - 1, max(-1, i - 5), -1):
                if tokens[j] in content and tokens[j] not in action_verbs:
                    subj = tokens[j]
                    break
            if subj:
                pairs.append((subj, tok))
    return pairs


def extract_signature(text: str) -> LinguisticSignature:
    """Extract a ``LinguisticSignature`` from a piece of text.

    Operates entirely locally — no network calls, no external NLP models.
    """
    if not text or len(text.strip()) < 10:
        return LinguisticSignature(
            text_len=0, entities=frozenset(), numbers=frozenset(),
            content_unigrams=frozenset(), content_bigrams=frozenset(),
            lexical_diversity=0.0, claim_vectors=[],
        )

    tokens  = _tokenize(text[:2000])  # cap at 2000 chars for speed
    content = _content_tokens(tokens)

    # Bigrams from content tokens
    bigrams: FrozenSet[Tuple[str, str]] = frozenset(
        (content[i], content[i + 1]) for i in range(len(content) - 1)
    )

    # Lexical diversity (type-token ratio over content tokens)
    ttr = len(set(content)) / len(content) if content else 0.0

    return LinguisticSignature(
        text_len         = len(text),
        entities         = _extract_entities(text),
        numbers          = _extract_numbers(text),
        content_unigrams = frozenset(content),
        content_bigrams  = bigrams,
        lexical_diversity= round(ttr, 3),
        claim_vectors    = _extract_claim_vectors(tokens, content),
    )


def paraphrase_similarity(sig_a: LinguisticSignature, sig_b: LinguisticSignature) -> float:
    """Compute a paraphrase similarity score (0.0 – 1.0) between two signatures.

    Weights:
      - Entity Jaccard    0.35  — same named entities = same topic/actors
      - Number Jaccard    0.20  — same figures = same claims
      - Bigram Jaccard    0.25  — shared content bigrams = similar framing
      - Claim overlap     0.20  — same (subject, verb) pairs

    Returns 0.0 if either signature is empty.
    """
    if sig_a.text_len == 0 or sig_b.text_len == 0:
        return 0.0

    def _jaccard(a: frozenset, b: frozenset) -> float:
        if not a and not b:
            return 0.0
        union = a | b
        if not union:
            return 0.0
        return len(a & b) / len(union)

    entity_j  = _jaccard(sig_a.entities, sig_b.entities)
    number_j  = _jaccard(sig_a.numbers,  sig_b.numbers)
    bigram_j  = _jaccard(sig_a.content_bigrams, sig_b.content_bigrams)

    # Claim vector overlap: count (subject, verb) pairs in common
    claims_a = set(sig_a.claim_vectors)
    claims_b = set(sig_b.claim_vectors)
    if claims_a or claims_b:
        claim_sim = len(claims_a & claims_b) / max(len(claims_a | claims_b), 1)
    else:
        # Fall back to subject-head unigram overlap
        subjects_a = frozenset(s for s, _ in sig_a.claim_vectors)
        subjects_b = frozenset(s for s, _ in sig_b.claim_vectors)
        claim_sim  = _jaccard(subjects_a, subjects_b) if (subjects_a or subjects_b) else 0.0

    score = (
        0.35 * entity_j
        + 0.20 * number_j
        + 0.25 * bigram_j
        + 0.20 * claim_sim
    )
    return round(min(1.0, score), 4)


# Thresholds for flagging
_PARAPHRASE_THRESHOLD      = 0.35   # paraphrase_similarity above this = likely paraphrase
_COSINE_LOWER_BOUND        = 0.60   # cosine above this = semantically related
_COSINE_UPPER_BOUND        = 0.92   # cosine below this = NOT a near-clone (cosine would catch those)


def detect_sophisticated_paraphrases(
    events: List[Dict[str, Any]],
    cosine_sim_matrix: Optional[Any] = None,
) -> List[Tuple[str, str, float, List[str]]]:
    """Detect sophisticated paraphrases — same claims, different wording.

    Focuses on the "paraphrase gap": pairs where cosine similarity is
    moderate (0.60–0.92) but linguistic signature overlap is HIGH — the
    hallmark of sophisticated coordinated messaging.

    Args:
        events:           List of event dicts (event_id, title, content).
        cosine_sim_matrix: Optional pre-computed cosine matrix (N×N numpy array).
                          If provided, used to pre-filter candidates.  If not
                          provided, all pairs are compared (slower for large N).

    Returns:
        List of (event_id_a, event_id_b, paraphrase_score, signal_list)
        sorted by descending paraphrase_score.  Only pairs above
        _PARAPHRASE_THRESHOLD are included.
    """
    if len(events) < 2:
        return []

    n = len(events)
    texts = [f"{e.get('title', '')} {e.get('content', '')}".strip() for e in events]

    # Extract signatures
    sigs = [extract_signature(t) for t in texts]

    results: List[Tuple[str, str, float, List[str]]] = []

    for i in range(n):
        for j in range(i + 1, n):
            # If we have a cosine matrix, skip pairs that are already
            # caught by COSINE_CLONE or are too dissimilar to be relevant
            if cosine_sim_matrix is not None:
                cos = float(cosine_sim_matrix[i, j])
                if cos < _COSINE_LOWER_BOUND:
                    continue   # too dissimilar — not even related
                if cos >= _COSINE_UPPER_BOUND:
                    continue   # already flagged by cosine path

            para_score = paraphrase_similarity(sigs[i], sigs[j])
            if para_score < _PARAPHRASE_THRESHOLD:
                continue

            eid_a = events[i].get("event_id", str(i))
            eid_b = events[j].get("event_id", str(j))

            signals: List[str] = [f"LINGUISTIC_PARAPHRASE:{para_score:.2f}"]

            # Annotate which sub-signals fired
            ent_j = _jaccard_score(sigs[i].entities, sigs[j].entities)
            if ent_j >= 0.40:
                signals.append(f"SHARED_ENTITIES:{ent_j:.0%}")

            num_j = _jaccard_score(sigs[i].numbers, sigs[j].numbers)
            if num_j >= 0.40:
                signals.append(f"SHARED_NUMBERS:{num_j:.0%}")

            claims_shared = set(sigs[i].claim_vectors) & set(sigs[j].claim_vectors)
            if claims_shared:
                signals.append(f"SHARED_CLAIMS:{len(claims_shared)}_pairs")

            results.append((eid_a, eid_b, para_score, signals))

    results.sort(key=lambda x: -x[2])
    logger.debug(
        "Linguistic paraphrase detection: %d events → %d paraphrase pairs found",
        n, len(results),
    )
    return results


def _jaccard_score(a: frozenset, b: frozenset) -> float:
    if not a and not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def score_event_pair_linguistic(
    event_a: Dict[str, Any],
    event_b: Dict[str, Any],
) -> Tuple[float, List[str]]:
    """Score a single event pair for linguistic paraphrase similarity.

    Convenience wrapper for calling from external modules.

    Returns:
        (paraphrase_score, signal_list)
    """
    text_a = f"{event_a.get('title', '')} {event_a.get('content', '')}".strip()
    text_b = f"{event_b.get('title', '')} {event_b.get('content', '')}".strip()

    sig_a = extract_signature(text_a)
    sig_b = extract_signature(text_b)
    score = paraphrase_similarity(sig_a, sig_b)

    signals: List[str] = []
    if score >= _PARAPHRASE_THRESHOLD:
        signals.append(f"LINGUISTIC_PARAPHRASE:{score:.2f}")
        ent_j = _jaccard_score(sig_a.entities, sig_b.entities)
        if ent_j >= 0.40:
            signals.append(f"SHARED_ENTITIES:{ent_j:.0%}")

    return score, signals
