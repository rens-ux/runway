import asyncio
import json

import httpx
import pytest

from runway.bench import run_benchmark


def _answer(text: str, stop: str = "end_turn") -> dict:
    return {"content": [{"type": "text", "text": text}], "stop_reason": stop, "usage": {"output_tokens": 50}}


def test_runway_400_is_counted_not_crashed(tmp_path):
    prompts = tmp_path / "p.jsonl"
    prompts.write_text('{"prompt": "Q1"}\n{"prompt": "Q2"}\n', encoding="utf-8")
    out = tmp_path / "out.json"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "upstream.test":
            body = json.loads(request.content)
            if body["max_tokens"] == 300:  # judge call
                return httpx.Response(200, json=_answer("YES"))
            return httpx.Response(200, json=_answer("Direct answer."))
        # Runway: cannot finish within max_tokens
        return httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                                                    "message": "too short"}})

    result = asyncio.run(run_benchmark(
        proxy_url="http://runway.test",
        model="m",
        judge_model="m",
        max_tokens=200,
        limit=10,
        prompts_path=str(prompts),
        out_path=str(out),
        anthropic_url="https://upstream.test",
        transport=httpx.MockTransport(handler),
    ))
    s = result["summary"]
    assert s["prompts"] == 2
    assert s["proxy_gave_up_rate"] == 1.0
    assert s["proxy_covered_rate"] == 0.0  # no answer, nothing to judge
    assert s["direct_covered_rate"] == 1.0
    assert s["avg_extra_output_tokens"] is None  # Runway answered nothing, so no average
    assert all(r["proxy_error"] == "too short" for r in result["rows"])
    assert "Runway 400" in result["summary_text"]
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["prompts"] == 2


def test_unexpected_proxy_status_is_an_error(tmp_path):
    prompts = tmp_path / "p.jsonl"
    prompts.write_text('{"prompt": "Q1"}\n', encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "upstream.test":
            return httpx.Response(200, json=_answer("ok"))
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(RuntimeError, match="Runway returned HTTP 500"):
        asyncio.run(run_benchmark(
            proxy_url="http://runway.test", model="m", judge_model="m", max_tokens=200, limit=1,
            prompts_path=str(prompts), out_path=str(tmp_path / "o.json"),
            anthropic_url="https://upstream.test", transport=httpx.MockTransport(handler),
        ))
