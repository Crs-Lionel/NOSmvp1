import importlib
import sys
import types


def test_reddit_can_publish_reflects_current_env(monkeypatch):
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("REDDIT_USERNAME", raising=False)
    monkeypatch.delenv("REDDIT_PASSWORD", raising=False)
    monkeypatch.delenv("REDDIT_SUBREDDITS", raising=False)

    import app.deployment.channels.reddit as reddit_module

    reddit_module = importlib.reload(reddit_module)
    channel = reddit_module.RedditChannel()
    assert channel.can_publish() is False

    monkeypatch.setenv("REDDIT_CLIENT_ID", "id")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "secret")
    monkeypatch.setenv("REDDIT_USERNAME", "user")
    monkeypatch.setenv("REDDIT_PASSWORD", "pass")
    monkeypatch.setenv("REDDIT_SUBREDDITS", "worldnews")

    assert channel.can_publish() is True


def test_reddit_publish_success(monkeypatch):
    monkeypatch.setenv("REDDIT_CLIENT_ID", "id")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "secret")
    monkeypatch.setenv("REDDIT_USERNAME", "user")
    monkeypatch.setenv("REDDIT_PASSWORD", "pass")
    monkeypatch.setenv("REDDIT_SUBREDDITS", "worldnews")

    import app.deployment.channels.reddit as reddit_module

    reddit_module = importlib.reload(reddit_module)

    class FakeSubmission:
        id = "abc123"
        permalink = "/r/worldnews/comments/abc123/demo/"

    class FakeSubreddit:
        def submit(self, **kwargs):
            return FakeSubmission()

    class FakeReddit:
        def subreddit(self, name):
            return FakeSubreddit()

    fake_praw = types.SimpleNamespace(Reddit=lambda **kwargs: FakeReddit())
    monkeypatch.setitem(sys.modules, "praw", fake_praw)

    result = reddit_module.RedditChannel().publish("body", "social_post", 7, metadata={"title": "Demo"})

    assert result.success is True
    assert result.post_url == "https://www.reddit.com/r/worldnews/comments/abc123/demo/"
    assert result.metadata["subreddit"] == "worldnews"
