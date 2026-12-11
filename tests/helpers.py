"""Shared test helpers: fake Anthropic and OpenAI responses and a scripted upstream."""

from __future__ import annotations

import httpx


def anthropic_response(text: str, stop: str = "end_turn", output: int = 10, inp: int = 5, thinking: int = 0,
                       content: list | None = None) -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-test",
        "content": content if content is not None else [{"type": "text", "text": text}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": inp, "output_tokens": output, "output_tokens_details": {"thinking_tokens": thinking}},
    }


def openai_response(text: str, finish: str = "stop", output: int = 10, inp: int = 5) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-test",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
        "usage": {"prompt_tokens": inp, "completion_tokens": output, "total_tokens": inp + output},
    }


class ScriptedUpstream:
    """Returns the scripted JSON responses in order and records every request body."""

    def __init__(self, *responses: dict | httpx.Response) -> None:
        self.responses = list(responses)
        self.bodies: list[dict] = []

    async def __call__(self, body: dict) -> httpx.Response:
        self.bodies.append(body)
        item = self.responses.pop(0)
        if isinstance(item, httpx.Response):
            return item
        return httpx.Response(200, json=item)
