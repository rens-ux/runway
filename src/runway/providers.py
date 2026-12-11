"""Adapters that teach the pipeline how each API's request and response look."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

from .prompts import budget_hint

# Normalized stop reasons used by the pipeline.
END = "end"  # the model finished on its own
LENGTH = "length"  # the output hit the token cap
OTHER = "other"  # tool call, refusal, pause, etc. Runway leaves these alone.


@dataclass
class Totals:
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0

    def add(self, other: "Totals") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.thinking_tokens += other.thinking_tokens


@dataclass
class Turn:
    text: str
    stop: str
    totals: Totals


def _positive_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


class AnthropicProvider:
    """Anthropic Messages API (POST /v1/messages)."""

    name = "anthropic"
    path = "/v1/messages"

    def base_url(self, settings: Any) -> str:
        return settings.anthropic_url.rstrip("/")

    def budget(self, body: dict) -> int | None:
        return _positive_int(body.get("max_tokens"))

    def supported(self, body: dict) -> bool:
        # Tool calls and other non-text answers are passed through untouched.
        return not body.get("tools")

    def add_hint(self, body: dict, tokens: int) -> dict:
        body = copy.deepcopy(body)
        hint = budget_hint(tokens)
        system = body.get("system")
        if not system:
            body["system"] = hint
        elif isinstance(system, str):
            body["system"] = f"{system}\n\n{hint}"
        else:
            body["system"] = [*system, {"type": "text", "text": hint}]
        return body

    def set_cap(self, body: dict, tokens: int) -> dict:
        body = copy.deepcopy(body)
        body["max_tokens"] = tokens
        return body

    def set_stream(self, body: dict, on: bool) -> dict:
        body = copy.deepcopy(body)
        body["stream"] = on
        return body

    def user_text(self, body: dict) -> str:
        parts = [_text_of(m.get("content")) for m in body.get("messages", []) if m.get("role") == "user"]
        return "\n\n".join(p for p in parts if p)

    def with_user_prompt(self, body: dict, prompt: str) -> dict:
        body = copy.deepcopy(body)
        body["messages"] = [{"role": "user", "content": prompt}]
        return body

    def append_user(self, body: dict, prompt: str) -> dict:
        body = copy.deepcopy(body)
        body["messages"] = [*body.get("messages", []), {"role": "user", "content": prompt}]
        return body

    def parse(self, data: dict) -> Turn:
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        has_other = any(b.get("type") not in ("text", "thinking", "redacted_thinking") for b in blocks)
        raw = data.get("stop_reason")
        if has_other or raw in ("tool_use", "pause_turn", "refusal"):
            stop = OTHER
        elif raw in ("end_turn", "stop_sequence"):
            stop = END
        elif raw in ("max_tokens", "model_context_window_exceeded"):
            stop = LENGTH
        else:
            stop = OTHER
        usage = data.get("usage") or {}
        details = usage.get("output_tokens_details") or {}
        totals = Totals(
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            thinking_tokens=details.get("thinking_tokens", 0),
        )
        return Turn(text=text, stop=stop, totals=totals)

    def build(self, base: dict, text: str, totals: Totals) -> dict:
        data = copy.deepcopy(base)
        data["content"] = [{"type": "text", "text": text}]
        data["stop_reason"] = "end_turn"
        data["stop_sequence"] = None
        data["usage"] = {"input_tokens": totals.input_tokens, "output_tokens": totals.output_tokens}
        return data

    def error_body(self, message: str) -> dict:
        return {"type": "error", "error": {"type": "invalid_request_error", "message": message}}

    def to_sse(self, data: dict) -> str:
        return anthropic_sse(data)


class OpenAIProvider:
    """OpenAI-compatible Chat Completions API (POST /v1/chat/completions)."""

    name = "openai"
    path = "/chat/completions"

    def _budget_key(self, body: dict) -> str:
        if "max_completion_tokens" not in body and "max_tokens" in body:
            return "max_tokens"
        return "max_completion_tokens"

    def base_url(self, settings: Any) -> str:
        return settings.openai_url.rstrip("/")

    def budget(self, body: dict) -> int | None:
        return _positive_int(body.get(self._budget_key(body)))

    def supported(self, body: dict) -> bool:
        return not body.get("tools") and not body.get("functions") and body.get("n") in (None, 1)

    def add_hint(self, body: dict, tokens: int) -> dict:
        body = copy.deepcopy(body)
        hint = budget_hint(tokens)
        messages = body.get("messages") or []
        if messages and messages[0].get("role") == "system":
            content = messages[0].get("content")
            if isinstance(content, list):
                messages[0]["content"] = [*content, {"type": "text", "text": hint}]
            else:
                messages[0]["content"] = f"{content}\n\n{hint}" if content else hint
        else:
            messages.insert(0, {"role": "system", "content": hint})
        body["messages"] = messages
        return body

    def set_cap(self, body: dict, tokens: int) -> dict:
        body = copy.deepcopy(body)
        body[self._budget_key(body)] = tokens
        return body

    def set_stream(self, body: dict, on: bool) -> dict:
        body = copy.deepcopy(body)
        body["stream"] = on
        body.pop("stream_options", None)
        return body

    def user_text(self, body: dict) -> str:
        parts = [_text_of(m.get("content")) for m in body.get("messages", []) if m.get("role") == "user"]
        return "\n\n".join(p for p in parts if p)

    def with_user_prompt(self, body: dict, prompt: str) -> dict:
        body = copy.deepcopy(body)
        system = [m for m in body.get("messages", []) if m.get("role") in ("system", "developer")]
        body["messages"] = [*system, {"role": "user", "content": prompt}]
        return body

    def append_user(self, body: dict, prompt: str) -> dict:
        body = copy.deepcopy(body)
        body["messages"] = [*body.get("messages", []), {"role": "user", "content": prompt}]
        return body

    def parse(self, data: dict) -> Turn:
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        raw = choice.get("finish_reason")
        if message.get("tool_calls") or message.get("function_call") or message.get("refusal"):
            stop = OTHER
        elif raw == "stop":
            stop = END
        elif raw == "length":
            stop = LENGTH
        else:
            stop = OTHER
        usage = data.get("usage") or {}
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
        totals = Totals(
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            thinking_tokens=reasoning,
        )
        return Turn(text=text, stop=stop, totals=totals)

    def build(self, base: dict, text: str, totals: Totals) -> dict:
        data = copy.deepcopy(base)
        choice = data["choices"][0]
        choice["message"] = {**choice.get("message", {}), "role": "assistant", "content": text}
        choice["finish_reason"] = "stop"
        data["usage"] = {
            "prompt_tokens": totals.input_tokens,
            "completion_tokens": totals.output_tokens,
            "total_tokens": totals.input_tokens + totals.output_tokens,
        }
        return data

    def error_body(self, message: str) -> dict:
        return {"error": {"message": message, "type": "invalid_request_error", "code": "max_tokens_too_small"}}

    def to_sse(self, data: dict) -> str:
        return openai_sse(data)


def anthropic_sse(data: dict) -> str:
    """Render a complete Messages response as the server-sent events a streaming client expects."""
    usage = data.get("usage") or {}
    start_message = {k: v for k, v in data.items() if k not in ("content", "usage")}
    start_message["content"] = []
    start_message["stop_reason"] = None
    start_message["usage"] = {"input_tokens": usage.get("input_tokens", 0), "output_tokens": 0}

    events: list[tuple[str, dict]] = [("message_start", {"type": "message_start", "message": start_message})]
    for index, block in enumerate(data.get("content") or []):
        kind = block.get("type")
        delta: dict | None
        if kind == "text":
            start = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": block.get("text", "")}
        elif kind == "thinking":
            start = {"type": "thinking", "thinking": "", "signature": ""}
            delta = {"type": "thinking_delta", "thinking": block.get("thinking", "")}
        elif kind == "tool_use":
            start = {"type": "tool_use", "id": block.get("id"), "name": block.get("name"), "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block.get("input", {}))}
        else:
            start = block
            delta = None
        events.append(("content_block_start", {"type": "content_block_start", "index": index, "content_block": start}))
        if delta is not None:
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index, "delta": delta}))
        if kind == "thinking" and block.get("signature"):
            sig = {"type": "signature_delta", "signature": block["signature"]}
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index, "delta": sig}))
        events.append(("content_block_stop", {"type": "content_block_stop", "index": index}))

    events.append(
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": data.get("stop_reason"), "stop_sequence": data.get("stop_sequence")},
                "usage": {"output_tokens": usage.get("output_tokens", 0)},
            },
        )
    )
    events.append(("message_stop", {"type": "message_stop"}))
    return "".join(f"event: {name}\ndata: {json.dumps(payload)}\n\n" for name, payload in events)


def openai_sse(data: dict) -> str:
    """Render a complete Chat Completions response as chunk events."""
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    base = {"id": data.get("id"), "object": "chat.completion.chunk", "created": data.get("created"), "model": data.get("model")}

    chunks = [{**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]}]
    if message.get("content"):
        chunks.append({**base, "choices": [{"index": 0, "delta": {"content": message["content"]}, "finish_reason": None}]})
    if message.get("tool_calls"):
        calls = [{"index": i, **tc} for i, tc in enumerate(message["tool_calls"])]
        chunks.append({**base, "choices": [{"index": 0, "delta": {"tool_calls": calls}, "finish_reason": None}]})
    chunks.append({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": choice.get("finish_reason")}]})
    if data.get("usage"):
        chunks.append({**base, "choices": [], "usage": data["usage"]})

    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


ANTHROPIC = AnthropicProvider()
OPENAI = OpenAIProvider()
