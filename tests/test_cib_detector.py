"""Tests for CIB (Coordinated Inauthentic Behavior) detector."""

import pytest
from unittest.mock import patch, MagicMock
import numpy as np

from app.intelligence.cib_detector import (
    run_cib_scan,
    score_events_for_cib,
    _parse_ts,
)


def _fake_embed(texts):
    """Return deterministic embeddings: first text gets vector A, rest get similar vectors."""
    base = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    similar = np.array([0.999, 0.001, 0.0], dtype=np.float32)
    different = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    vecs = []
    for i, _ in enumerate(texts):
        if i == 0:
            vecs.append(base)
        elif i < 4:
            vecs.append(similar)
        else:
            vecs.append(different)
    return vecs


@patch("app.intelligence.cib_detector.embed_texts", side_effect=_fake_embed)
def test_detects_cross_platform_sync(mock_embed):
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)

    events = [
        {"event_id": "e1", "platform": "twitter", "source": "twitter",
         "title": "India narrative", "content": "India test content A",
         "created_at": now.isoformat()},
        {"event_id": "e2", "platform": "reddit", "source": "reddit",
         "title": "India narrative", "content": "India test content B",
         "created_at": (now + timedelta(minutes=5)).isoformat()},
        {"event_id": "e3", "platform": "twitter", "source": "twitter_alt",
         "title": "India narrative", "content": "India test content C",
         "created_at": (now + timedelta(minutes=8)).isoformat()},
    ]

    results = score_events_for_cib(events)
    assert len(results) > 0
    scores = [r[1] for r in results]
    assert max(scores) > 0.0


@patch("app.intelligence.cib_detector.embed_texts", side_effect=_fake_embed)
def test_no_flag_for_single_platform(mock_embed):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()

    events = [
        {"event_id": "e1", "platform": "twitter", "source": "twitter",
         "title": "Test", "content": "Content A", "created_at": now},
        {"event_id": "e2", "platform": "twitter", "source": "twitter",
         "title": "Test", "content": "Content B", "created_at": now},
    ]
    results = score_events_for_cib(events)
    # Same platform — should have lower or zero score
    scores = [r[1] for r in results]
    # No cross-platform signal → score should be 0 or very low
    assert all(s < 0.4 for s in scores)


def test_empty_events():
    results = score_events_for_cib([])
    assert results == []


def test_single_event():
    results = score_events_for_cib([
        {"event_id": "e1", "platform": "twitter", "source": "twitter",
         "title": "Solo", "content": "Alone content", "created_at": None}
    ])
    assert results == []


def test_parse_ts_valid():
    ts = _parse_ts("2026-03-18T10:00:00Z")
    assert ts is not None
    assert ts.year == 2026


def test_parse_ts_none():
    assert _parse_ts(None) is None
    assert _parse_ts("") is None


def test_parse_ts_invalid():
    assert _parse_ts("not-a-date") is None


def test_run_cib_scan_skips_when_hash_fallback_active(monkeypatch):
    import app.intelligence.cib_detector as cib_module

    monkeypatch.setattr(
        cib_module,
        "get_settings",
        lambda: type("Settings", (), {"embedding_fallback_mode": "hash"})(),
    )
    monkeypatch.setattr(
        cib_module,
        "connect",
        lambda: (_ for _ in ()).throw(AssertionError("DB should not be touched when scan is skipped")),
    )

    result = run_cib_scan()

    assert result["skipped"] is True
    assert result["reason"] == "hash_embeddings_active"


def test_run_cib_scan_continues_with_real_embeddings(monkeypatch):
    import app.intelligence.cib_detector as cib_module

    class FakeConnection:
        pass

    monkeypatch.setattr(
        cib_module,
        "get_settings",
        lambda: type("Settings", (), {"embedding_fallback_mode": "local_only"})(),
    )
    monkeypatch.setattr(cib_module, "connect", lambda: FakeConnection())
    monkeypatch.setattr(cib_module, "return_connection", lambda conn: None)
    monkeypatch.setattr(
        cib_module,
        "execute",
        lambda conn, query, params: type("Cursor", (), {"fetchall": lambda self: []})(),
    )

    result = run_cib_scan()

    assert result == {"scanned": 0, "flagged": 0}
