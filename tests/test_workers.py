from app.services import event_bus
from app.workers.clean_worker import process_next_event as process_clean_event
from app.workers.dedup_worker import process_next_event as process_dedup_event


def setup_function():
    event_bus.clear_all_queues()


def test_clean_worker_normalizes_content():
    event_bus.publish_raw(
        {
            "content": "India!!! Visit https://example.com NOW",
            "metadata": {},
        }
    )

    assert process_clean_event() is True

    cleaned = event_bus.consume_clean()
    assert cleaned["content"] == "india visit now"


def test_dedup_worker_filters_relevant_content():
    event_bus.publish_clean(
        {
            "content": "India and economy discussion",
            "metadata": {},
        }
    )

    assert process_dedup_event() is True

    filtered = event_bus.consume_filter()
    assert filtered["content"] == "India and economy discussion"


def test_dedup_worker_skips_irrelevant_content():
    event_bus.publish_clean(
        {
            "content": "Totally unrelated gardening notes",
            "metadata": {},
        }
    )

    assert process_dedup_event() is True
    assert event_bus.consume_filter() is None
