import json

from runway.providers import anthropic_sse, openai_sse
from tests.helpers import anthropic_response, openai_response


def test_anthropic_sse_has_full_event_sequence():
    text = anthropic_sse(anthropic_response("Hi there."))
    events = [line[len("event: "):] for line in text.splitlines() if line.startswith("event: ")]
    assert events == ["message_start", "content_block_start", "content_block_delta",
                      "content_block_stop", "message_delta", "message_stop"]
    data_lines = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
    deltas = [d["delta"]["text"] for d in data_lines if d["type"] == "content_block_delta"]
    assert deltas == ["Hi there."]


def test_openai_sse_ends_with_done():
    text = openai_sse(openai_response("Hi."))
    assert text.endswith("data: [DONE]\n\n")
    chunks = [json.loads(line[6:]) for line in text.splitlines()
              if line.startswith("data: ") and line != "data: [DONE]"]
    assert any(c["choices"] and c["choices"][0]["delta"].get("content") == "Hi." for c in chunks)
