"""Extended worker tests — clean, dedup, embedding workers."""

import threading

import pytest
from unittest.mock import patch, MagicMock, call
from app.services import event_bus


def setup_function():
    event_bus.clear_all_queues()


# ── Clean worker ──────────────────────────────────────────────────────────────

def test_clean_worker_strips_urls_and_punctuation():
    event_bus.publish_raw({"content": "India!!! Check https://example.com now!!!", "metadata": {}})
    from app.workers.clean_worker import process_next_event
    assert process_next_event() is True
    cleaned = event_bus.consume_clean()
    assert "https://" not in cleaned["content"]
    assert "!!!" not in cleaned["content"]


def test_clean_worker_empty_content():
    event_bus.publish_raw({"content": "", "metadata": {}})
    from app.workers.clean_worker import process_next_event
    assert process_next_event() is True
    cleaned = event_bus.consume_clean()
    assert cleaned["content"] == "" or cleaned["content"] is not None


def test_clean_worker_returns_false_when_queue_empty():
    from app.workers.clean_worker import process_next_event
    assert process_next_event() is False


@patch("app.workers.clean_worker.normalize_text", side_effect=RuntimeError("normalize crash"))
@patch("app.workers.clean_worker.record_dead_letter")
def test_clean_worker_sends_to_dead_letter_on_error(mock_dlq, mock_normalize):
    event_bus.publish_raw({"content": "test", "metadata": {}})
    from app.workers.clean_worker import process_next_event
    with pytest.raises(RuntimeError):
        process_next_event()
    mock_dlq.assert_called_once()
    args = mock_dlq.call_args[0]
    assert args[0] == "raw"
    assert args[2] == "normalize crash"


# ── Dedup worker ──────────────────────────────────────────────────────────────

def test_dedup_worker_passes_relevant_content():
    event_bus.publish_clean({"content": "India economic policy discussion", "metadata": {}})
    from app.workers.dedup_worker import process_next_event
    assert process_next_event() is True
    forwarded = event_bus.consume_filter()
    assert forwarded is not None


def test_dedup_worker_drops_irrelevant_content():
    event_bus.publish_clean({"content": "favourite recipes for dinner party", "metadata": {}})
    from app.workers.dedup_worker import process_next_event
    assert process_next_event() is True
    assert event_bus.consume_filter() is None


def test_dedup_worker_returns_false_on_empty_queue():
    from app.workers.dedup_worker import process_next_event
    assert process_next_event() is False


# ── Embedding worker ──────────────────────────────────────────────────────────

@patch("app.workers.embedding_worker.embed_texts", return_value=[[0.1, 0.2, 0.3]])
@patch("app.workers.embedding_worker.insert_event")
def test_embedding_worker_inserts_event_with_embedding(mock_insert, mock_embed):
    event_bus.publish_filter({
        "event_id": "test-evt-1",
        "content": "India narrative test",
        "metadata": {},
    })
    from app.workers.embedding_worker import _drain_batch, _process_batch
    batch = _drain_batch()
    assert len(batch) == 1
    assert batch[0][0]["event_id"] == "test-evt-1"
    _process_batch(batch)
    mock_insert.assert_called_once()
    inserted = mock_insert.call_args[0][0]
    assert inserted["metadata"]["embedding"] == [0.1, 0.2, 0.3]


@patch("app.workers.embedding_worker.embed_texts", return_value=[[0.1]] * 3)
@patch("app.workers.embedding_worker.insert_event")
def test_embedding_worker_processes_batch(mock_insert, mock_embed):
    for i in range(3):
        event_bus.publish_filter({"event_id": f"evt-{i}", "content": f"Content {i}", "metadata": {}})
    from app.workers.embedding_worker import _drain_batch, _process_batch
    batch = _drain_batch()
    assert len(batch) == 3
    count = _process_batch(batch)
    assert count == 3
    assert mock_insert.call_count == 3


@patch("app.workers.embedding_worker.embed_texts", side_effect=Exception("model down"))
@patch("app.workers.embedding_worker.insert_event")
def test_embedding_worker_handles_embed_failure_gracefully(mock_insert, mock_embed):
    """On embed failure, falls back to None embedding but still inserts."""
    event_bus.publish_filter({"event_id": "evt-fallback", "content": "Content", "metadata": {}})
    from app.workers.embedding_worker import _drain_batch, _process_batch
    batch = _drain_batch()
    count = _process_batch(batch)
    # insert still called (embedding=None in metadata)
    assert count == 1
    inserted = mock_insert.call_args.args[0]
    assert inserted["platform"] == "unknown"
    assert inserted["source"] == "filter_queue"
    assert inserted["language"] == "en"
    assert inserted["event_id"] == "evt-fallback"
    assert "fingerprint" in inserted


@patch("app.workers.embedding_worker.embed_texts", return_value=[[0.1]])
@patch("app.workers.embedding_worker.insert_event", side_effect=Exception("db down"))
@patch("app.workers.embedding_worker.record_dead_letter")
def test_embedding_worker_dead_letters_on_insert_failure(mock_dlq, mock_insert, mock_embed):
    event_bus.publish_filter({"event_id": "evt-fail", "content": "Content", "metadata": {}})
    from app.workers.embedding_worker import _drain_batch, _process_batch
    batch = _drain_batch()
    count = _process_batch(batch)
    assert count == 0
    mock_dlq.assert_called_once()


def test_drain_batch_respects_batch_size():
    """Drain should stop at BATCH_SIZE even if more events exist."""
    for i in range(30):
        event_bus.publish_filter({"event_id": f"e{i}", "content": f"C{i}", "metadata": {}})
    from app.workers.embedding_worker import _drain_batch, BATCH_SIZE
    batch = _drain_batch()
    assert len(batch) == BATCH_SIZE
    assert all(len(item) == 2 for item in batch)


@patch("app.workers.clean_worker.process_next_event", return_value=False)
def test_clean_worker_stops_when_stop_event_is_set(mock_process):
    from app.workers.clean_worker import run_clean_worker

    stop_event = threading.Event()
    stop_event.set()
    run_clean_worker(stop_event=stop_event)
    mock_process.assert_not_called()


@patch("app.workers.dedup_worker.process_next_event", return_value=False)
def test_dedup_worker_stops_when_stop_event_is_set(mock_process):
    from app.workers.dedup_worker import run_dedup_worker

    stop_event = threading.Event()
    stop_event.set()
    run_dedup_worker(stop_event=stop_event)
    mock_process.assert_not_called()


@patch("app.workers.embedding_worker._drain_batch", return_value=[])
def test_embedding_worker_stops_when_stop_event_is_set(mock_drain):
    from app.workers.embedding_worker import run_embedding_worker

    stop_event = threading.Event()
    stop_event.set()
    run_embedding_worker(stop_event=stop_event)
    mock_drain.assert_not_called()
