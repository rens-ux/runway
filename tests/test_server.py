import json

import httpx
from fastapi.testclient import TestClient

from runway.config import Settings
from runway.server import create_app
from tests.helpers import anthropic_response, openai_response


def make_client(responses, record):
    """Build the app with a fake upstream that serves `responses` in order."""
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        record.append({"url": str(request.url), "body": json.loads(request.content or b"{}")})
        return httpx.Response(200, json=queue.pop(0))

    settings = Settings(log_file=None, plan=False, anthropic_url="https://upstream.test", openai_url="https://openai.test/v1")
    app = create_app(settings, transport=httpx.MockTransport(handler))
    return TestClient(app)


def test_healthz():
    client = make_client([], [])
    assert client.get("/healthz").json()["ok"] is True


def test_root_is_answered_locally_not_forwarded():
    seen = []
    client = make_client([], seen)
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["service"] == "runway"
    assert seen == []  # no upstream call


def test_unreachable_upstream_returns_502_not_500():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    settings = Settings(log_file=None, plan=False, anthropic_url="https://upstream.test")
    client = TestClient(create_app(settings, transport=httpx.MockTransport(handler)))
    resp = client.post("/v1/messages", json={"model": "m", "max_tokens": 100,
                                             "messages": [{"role": "user", "content": "Hi"}]})
    assert resp.status_code == 502
    assert "could not reach the upstream API" in resp.json()["error"]["message"]
    passthrough = client.get("/v1/models")
    assert passthrough.status_code == 502


def test_messages_non_streaming_finishes_answer():
    seen = []
    client = make_client(
        [anthropic_response("Part one. ", stop="max_tokens", output=85),
         anthropic_response("Part two.", output=12)],
        seen,
    )
    resp = client.post("/v1/messages", json={"model": "m", "max_tokens": 100,
                                             "messages": [{"role": "user", "content": "Hi"}]})
    assert resp.status_code == 200
    assert resp.json()["content"][0]["text"] == "Part one. Part two."
    assert seen[0]["url"] == "https://upstream.test/v1/messages"
    assert len(seen) == 2


def test_messages_streaming_returns_event_stream():
    seen = []
    client = make_client([anthropic_response("Hello there.")], seen)
    resp = client.post("/v1/messages", json={"model": "m", "max_tokens": 100, "stream": True,
                                             "messages": [{"role": "user", "content": "Hi"}]})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "event: message_start" in resp.text
    assert '"text": "Hello there."' in resp.text
    assert "event: message_stop" in resp.text


def test_request_with_tools_is_passed_through():
    seen = []
    client = make_client([anthropic_response("ok")], seen)
    body = {"model": "m", "max_tokens": 100, "tools": [{"name": "f", "input_schema": {"type": "object"}}],
            "messages": [{"role": "user", "content": "Hi"}]}
    resp = client.post("/v1/messages", json=body)
    assert resp.status_code == 200
    assert seen[0]["body"] == body  # untouched: no budget hint, no cap change


def test_openai_chat_completions_route():
    seen = []
    client = make_client([openai_response("Done.", finish="stop")], seen)
    resp = client.post("/v1/chat/completions", json={"model": "gpt", "max_completion_tokens": 50,
                                                     "messages": [{"role": "user", "content": "Hi"}]})
    assert resp.json()["choices"][0]["message"]["content"] == "Done."
    assert seen[0]["url"] == "https://openai.test/v1/chat/completions"
