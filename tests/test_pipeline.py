import asyncio

import httpx

from runway.config import Settings
from runway.pipeline import run, should_run
from runway.providers import ANTHROPIC, OPENAI
from tests.helpers import ScriptedUpstream, anthropic_response, openai_response

SETTINGS = Settings(log_file=None)
BODY = {"model": "claude-test", "max_tokens": 100, "messages": [{"role": "user", "content": "Explain X."}]}


def go(provider, body, upstream, settings=SETTINGS):
    return asyncio.run(run(provider, body, upstream, settings))


def test_complete_answer_is_returned_unchanged():
    up = ScriptedUpstream(anthropic_response("Full answer.", output=40))
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 200
    assert out.data == anthropic_response("Full answer.", output=40)
    assert out.meta["strategy"] == "none"
    assert out.meta["complete"] is True
    assert out.meta["calls"] == 1


def test_first_call_uses_reserve_and_budget_hint():
    up = ScriptedUpstream(anthropic_response("ok"))
    go(ANTHROPIC, BODY, up)
    first = up.bodies[0]
    assert first["max_tokens"] == 85  # 100 minus 15% reserve
    assert "about 85 tokens" in first["system"]
    assert first["stream"] is False


def test_cut_off_answer_is_finished_in_reserve():
    up = ScriptedUpstream(
        anthropic_response("Part one. ", stop="max_tokens", output=85),
        anthropic_response("Part two.", stop="end_turn", output=12),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 200
    assert out.data["content"] == [{"type": "text", "text": "Part one. Part two."}]
    assert out.data["stop_reason"] == "end_turn"
    assert out.data["usage"]["output_tokens"] == 97
    assert out.meta["strategy"] == "finish"
    assert out.meta["calls"] == 2
    assert out.meta["extra_output_tokens"] == 12
    second = up.bodies[1]
    assert second["max_tokens"] == 15
    assert "<partial_answer>\nPart one. \n</partial_answer>" in second["messages"][-1]["content"]
    # Continuation is a user turn, never an assistant prefill.
    assert second["messages"][-1]["role"] == "user"


def test_still_cut_off_falls_back_to_compress():
    up = ScriptedUpstream(
        anthropic_response("A", stop="max_tokens", output=85),
        anthropic_response("B", stop="max_tokens", output=15),
        anthropic_response("Short complete answer.", stop="end_turn", output=60),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 200
    assert out.data["content"][0]["text"] == "Short complete answer."
    assert out.meta["strategy"] == "compress"
    assert out.meta["calls"] == 3
    third = up.bodies[2]
    assert third["max_tokens"] == 100
    assert len(third["messages"]) == 1
    assert "Explain X." in third["messages"][0]["content"]
    assert "about 70 tokens" in third["messages"][0]["content"]


def test_compress_retries_with_smaller_target():
    up = ScriptedUpstream(
        anthropic_response("A", stop="max_tokens", output=85),
        anthropic_response("B", stop="max_tokens", output=15),
        anthropic_response("C", stop="max_tokens", output=100),
        anthropic_response("Tight answer.", stop="end_turn", output=30),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.meta["strategy"] == "compress"
    assert out.meta["calls"] == 4
    assert "about 35 tokens" in up.bodies[3]["messages"][0]["content"]


def test_never_returns_a_cut_off_answer():
    up = ScriptedUpstream(
        anthropic_response("A", stop="max_tokens", output=85),
        anthropic_response("B", stop="max_tokens", output=15),
        anthropic_response("C", stop="max_tokens", output=100),
        anthropic_response("D", stop="max_tokens", output=100),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 502
    assert out.data is None
    assert out.error["error"]["type"] == "api_error"
    assert out.meta["strategy"] == "failed"
    assert out.meta["complete"] is False


def test_tool_use_is_passed_through_without_strategies():
    tool_answer = anthropic_response("", stop="tool_use",
                                     content=[{"type": "tool_use", "id": "t1", "name": "f", "input": {}}])
    up = ScriptedUpstream(tool_answer)
    out = go(ANTHROPIC, BODY, up)
    assert out.data == tool_answer
    assert out.meta["strategy"] == "passthrough"
    assert out.meta["calls"] == 1


def test_upstream_error_is_relayed():
    up = ScriptedUpstream(httpx.Response(429, json={"error": "rate"}))
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 429
    assert out.raw.status_code == 429


def test_should_run_guards():
    assert should_run(ANTHROPIC, BODY, SETTINGS)
    assert not should_run(ANTHROPIC, {"messages": []}, SETTINGS)  # no max_tokens
    assert not should_run(ANTHROPIC, {**BODY, "tools": [{"name": "f"}]}, SETTINGS)
    assert not should_run(ANTHROPIC, {**BODY, "max_tokens": 4}, SETTINGS)
    off = Settings(log_file=None, finish=False, compress=False)
    assert not should_run(ANTHROPIC, BODY, off)


def test_openai_finish_flow():
    body = {"model": "gpt-test", "max_completion_tokens": 100,
            "messages": [{"role": "user", "content": "Explain X."}]}
    up = ScriptedUpstream(
        openai_response("Part one. ", finish="length", output=85),
        openai_response("Part two.", finish="stop", output=12),
    )
    out = go(OPENAI, body, up)
    assert out.data["choices"][0]["message"]["content"] == "Part one. Part two."
    assert out.data["choices"][0]["finish_reason"] == "stop"
    assert out.data["usage"]["completion_tokens"] == 97
    assert up.bodies[0]["max_completion_tokens"] == 85
    assert up.bodies[0]["messages"][0]["role"] == "system"  # hint inserted
    assert up.bodies[1]["max_completion_tokens"] == 15
    assert out.meta["strategy"] == "finish"
