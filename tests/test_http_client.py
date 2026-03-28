import requests


def test_http_get_retries_after_request_error(monkeypatch):
    from app.services import http_client

    calls = {"count": 0}

    class Response:
        status_code = 200

    def fake_request(method, url, timeout, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise requests.RequestException("temporary failure")
        return Response()

    monkeypatch.setattr(http_client.requests, "request", fake_request)
    monkeypatch.setattr(http_client.time, "sleep", lambda _: None)

    response = http_client.get(
        "https://example.com",
        attempts=2,
        backoff=0,
    )

    assert response.status_code == 200
    assert calls["count"] == 2
