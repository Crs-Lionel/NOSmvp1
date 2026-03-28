import importlib
import sys
import types


def test_twitter_can_publish_reflects_current_env(monkeypatch):
    monkeypatch.delenv("TWITTER_API_KEY", raising=False)
    monkeypatch.delenv("TWITTER_API_SECRET", raising=False)
    monkeypatch.delenv("TWITTER_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("TWITTER_ACCESS_TOKEN_SECRET", raising=False)

    import app.deployment.channels.twitter as twitter_module

    twitter_module = importlib.reload(twitter_module)
    channel = twitter_module.TwitterChannel()
    assert channel.can_publish() is False

    monkeypatch.setenv("TWITTER_API_KEY", "key")
    monkeypatch.setenv("TWITTER_API_SECRET", "secret")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN", "token")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN_SECRET", "access")

    assert channel.can_publish() is True


def test_twitter_publish_success_uses_live_env(monkeypatch):
    monkeypatch.setenv("TWITTER_API_KEY", "key")
    monkeypatch.setenv("TWITTER_API_SECRET", "secret")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN", "token")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN_SECRET", "access")

    import app.deployment.channels.twitter as twitter_module

    twitter_module = importlib.reload(twitter_module)

    class FakeClient:
        def create_tweet(self, **kwargs):
            return types.SimpleNamespace(data={"id": "12345"})

    fake_tweepy = types.SimpleNamespace(Client=lambda **kwargs: FakeClient())
    monkeypatch.setitem(sys.modules, "tweepy", fake_tweepy)

    result = twitter_module.TwitterChannel().publish("hello world", "social_post", 42)

    assert result.success is True
    assert result.post_url == "https://twitter.com/i/web/status/12345"
