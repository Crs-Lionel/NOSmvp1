from types import SimpleNamespace


def test_finance_collector_handles_empty_broken_feed(monkeypatch):
    from app.collectors import finance_news_collector as collector

    monkeypatch.setattr(collector, "FINANCE_FEEDS", ["https://example.com/broken-feed"])
    monkeypatch.setattr(
        collector.feedparser,
        "parse",
        lambda url: SimpleNamespace(
            bozo=True,
            bozo_exception=RuntimeError("bad feed"),
            entries=[],
            feed={}
        )
    )

    collector.fetch_finance_news()


def test_news_collector_skips_without_api_key(monkeypatch):
    from app.collectors import news_collector as collector

    class DummySettings:
        newsapi_key = ""

    monkeypatch.setattr(collector, "get_settings", lambda: DummySettings())

    collector.fetch_news()
