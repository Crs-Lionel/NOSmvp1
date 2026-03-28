"""Tests for narrative_fingerprint — lexical fingerprint generation and similarity."""

import hashlib

import pytest

from app.intelligence.narrative_fingerprint import (
    _tokenise,
    _bigrams,
    generate_fingerprint,
    fingerprint_similarity,
)


# ── Tokeniser ──────────────────────────────────────────────────────────────────

def test_tokenise_lowercases():
    tokens = _tokenise("ELECTION Fraud")
    assert all(t == t.lower() for t in tokens)


def test_tokenise_strips_punctuation():
    tokens = _tokenise("vote! manipulation, fraud.")
    assert all(c.isalnum() or c == "_" for t in tokens for c in t)


def test_tokenise_removes_stop_words():
    tokens = _tokenise("the election is happening in the country")
    assert "the" not in tokens
    assert "is" not in tokens
    assert "in" not in tokens


def test_tokenise_removes_short_words():
    tokens = _tokenise("go to it")
    assert all(len(t) > 2 for t in tokens)


def test_tokenise_returns_content_words():
    tokens = _tokenise("election fraud manipulation propaganda")
    assert "election" in tokens
    assert "fraud" in tokens


# ── Bigrams ───────────────────────────────────────────────────────────────────

def test_bigrams_format():
    toks = ["election", "fraud", "vote"]
    bigrams = _bigrams(toks)
    assert bigrams == ["election_fraud", "fraud_vote"]


def test_bigrams_empty_list():
    assert _bigrams([]) == []


def test_bigrams_single_token():
    assert _bigrams(["word"]) == []


# ── generate_fingerprint ───────────────────────────────────────────────────────

def test_fingerprint_returns_string():
    fp = generate_fingerprint(["Election fraud is rampant"])
    assert isinstance(fp, str)


def test_fingerprint_contains_hash_suffix():
    fp = generate_fingerprint(["Some narrative text here with real content"])
    assert "||" in fp


def test_fingerprint_empty_list():
    fp = generate_fingerprint([])
    assert "empty" in fp
    assert "||" in fp


def test_fingerprint_is_deterministic():
    texts = ["Election fraud vote manipulation ballot counting"]
    fp1 = generate_fingerprint(texts)
    fp2 = generate_fingerprint(texts)
    assert fp1 == fp2


def test_fingerprint_differs_for_different_texts():
    fp1 = generate_fingerprint(["Election fraud propaganda campaign"])
    fp2 = generate_fingerprint(["Climate change renewable energy solar wind"])
    assert fp1 != fp2


def test_fingerprint_similar_texts_share_keywords():
    texts1 = ["Election fraud vote manipulation ballot"]
    texts2 = ["Election fraud vote manipulation ballot counting irregularities"]
    fp1 = generate_fingerprint(texts1)
    fp2 = generate_fingerprint(texts2)
    # They should be highly similar since content heavily overlaps
    sim = fingerprint_similarity(fp1, fp2)
    assert sim >= 0.5


# ── fingerprint_similarity ────────────────────────────────────────────────────

def test_identical_fingerprints_score_1():
    fp = generate_fingerprint(["Election fraud is real"])
    assert fingerprint_similarity(fp, fp) == pytest.approx(1.0)


def test_completely_different_fingerprints_score_low():
    fp1 = generate_fingerprint(["election fraud manipulation"])
    fp2 = generate_fingerprint(["climate solar energy renewable temperature"])
    sim = fingerprint_similarity(fp1, fp2)
    assert sim < 0.3


def test_similarity_handles_hash_suffix():
    """Hash suffix after || must be stripped before comparison."""
    fp1 = "election fraud vote ||abc123"
    fp2 = "election fraud vote ||def456"
    # Same keywords, different hash — should be 1.0
    assert fingerprint_similarity(fp1, fp2) == pytest.approx(1.0)


def test_similarity_symmetric():
    fp1 = generate_fingerprint(["election fraud vote counting"])
    fp2 = generate_fingerprint(["fraud vote counting manipulation"])
    assert fingerprint_similarity(fp1, fp2) == pytest.approx(fingerprint_similarity(fp2, fp1))


def test_similarity_empty_strings():
    assert fingerprint_similarity("", "") == 0.0


def test_similarity_one_empty():
    fp = generate_fingerprint(["election fraud"])
    assert fingerprint_similarity(fp, "") == 0.0


def test_campaign_grouping_threshold():
    """Narratives with ≥0.40 similarity should be considered same campaign."""
    texts_a = ["Election fraud vote manipulation ballot counting irregularities"]
    texts_b = ["Vote manipulation ballot counting fraud election rigging"]
    fp_a = generate_fingerprint(texts_a)
    fp_b = generate_fingerprint(texts_b)
    sim = fingerprint_similarity(fp_a, fp_b)
    # These share many terms — should exceed the 0.40 campaign threshold
    assert sim >= 0.40, f"Expected ≥0.40 for similar narratives, got {sim:.2f}"
