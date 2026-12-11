import asyncio

import httpx

from runway.config import Settings
from runway.pipeline import run, should_run
from runway.providers import ANTHROPIC, OPENAI
from tests.helpers import ScriptedUpstream, anthropic_response, openai_response

SETTINGS = Settings(log_file=None, plan=False)  # parts logic only
PLAN = Settings(log_file=None)  # planning on (default)
BODY = {"model": "claude-test", "max_tokens": 100, "messages": [{"role": "user", "content": "Explain X."}]}


def go(provider, body, upstream, settings=SETTINGS):
    return asyncio.run(run(provider, body, upstream, settings))


def caps(upstream):
    return [b["max_tokens"] for b in upstream.bodies]


def test_complete_answer_is_returned_unchanged():
    up = ScriptedUpstream(anthropic_response("Full answer.", output=40))
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 200
    assert out.data == anthropic_response("Full answer.", output=40)
    assert out.meta["strategy"] == "none"
    assert out.meta["calls"] == 1


def test_first_part_gets_half_and_total_budget_is_told():
    up = ScriptedUpstream(anthropic_response("ok"))
    go(ANTHROPIC, BODY, up)
    assert caps(up) == [50]
    assert "about 100 tokens" in up.bodies[0]["system"]
    assert up.bodies[0]["stream"] is False


def test_cut_off_part_continues_with_tokens_left():
    up = ScriptedUpstream(
        anthropic_response("Part one. ", stop="max_tokens", output=50),
        anthropic_response("Part two.", stop="end_turn", output=40),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 200
    assert out.data["content"] == [{"type": "text", "text": "Part one. Part two."}]
    assert out.data["stop_reason"] == "end_turn"
    assert out.data["usage"]["output_tokens"] == 90
    assert out.meta["strategy"] == "chunked"
    assert caps(up) == [50, 25]  # the second part is capped by what is left (50)
    prompt = up.bodies[1]["messages"][-1]["content"]
    assert "You have 50 tokens left" in prompt
    assert "<answer_so_far>\nPart one. \n</answer_so_far>" in prompt
    assert up.bodies[1]["messages"][-1]["role"] == "user"  # never an assistant prefill


def test_total_output_never_exceeds_max_tokens_and_ends_with_400():
    up = ScriptedUpstream(
        anthropic_response("A", stop="max_tokens", output=50),
        anthropic_response("B", stop="max_tokens", output=25),
        anthropic_response("C", stop="max_tokens", output=12),
        anthropic_response("D", stop="max_tokens", output=13),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 400
    assert out.data is None
    assert out.error["error"]["type"] == "invalid_request_error"
    assert "max_tokens=100 is too short" in out.error["error"]["message"]
    assert out.meta["strategy"] == "failed"
    assert out.meta["calls"] == 4
    assert caps(up) == [50, 25, 12, 13]
    assert sum(caps(up)) == 100


def test_answer_can_finish_in_a_later_part():
    up = ScriptedUpstream(
        anthropic_response("A ", stop="max_tokens", output=50),
        anthropic_response("B ", stop="max_tokens", output=25),
        anthropic_response("C.", stop="end_turn", output=10),
    )
    out = go(ANTHROPIC, BODY, up)
    assert out.status == 200
    assert out.data["content"][0]["text"] == "A B C."
    assert out.meta["calls"] == 3
    assert out.meta["output_tokens"] == 85


def test_tool_use_is_passed_through_without_parts():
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
    assert not should_run(ANTHROPIC, BODY, Settings(log_file=None, finish=False))


def test_openai_parts_stay_within_budget():
    body = {"model": "gpt-test", "max_completion_tokens": 100,
            "messages": [{"role": "user", "content": "Explain X."}]}
    up = ScriptedUpstream(
        openai_response("Part one. ", finish="length", output=50),
        openai_response("Part two.", finish="stop", output=12),
    )
    out = go(OPENAI, body, up)
    assert out.data["choices"][0]["message"]["content"] == "Part one. Part two."
    assert out.data["choices"][0]["finish_reason"] == "stop"
    assert out.data["usage"]["completion_tokens"] == 62
    assert up.bodies[0]["max_completion_tokens"] == 50
    assert up.bodies[0]["messages"][0]["role"] == "system"  # total budget hint inserted
    assert up.bodies[1]["max_completion_tokens"] == 25
    assert out.meta["strategy"] == "chunked"


def test_plan_is_asked_first_and_not_returned():
    up = ScriptedUpstream(
        anthropic_response("1. Define it (40 words)\n2. Example (40 words)", output=15),
        anthropic_response("Full answer.", output=40),
    )
    out = go(ANTHROPIC, BODY, up, PLAN)
    assert out.status == 200
    assert out.data["content"] == [{"type": "text", "text": "Full answer."}]  # plan not shown
    assert out.meta["strategy"] == "planned"
    assert out.meta["plan_tokens"] == 15
    assert out.meta["output_tokens"] == 55
    assert caps(up) == [15, 42]  # plan: 15% of 100; first part: 50% of the 85 left
    assert "Before you answer" in up.bodies[0]["messages"][-1]["content"]
    prompt = up.bodies[1]["messages"][-1]["content"]
    assert "<plan>\n1. Define it (40 words)" in prompt


def test_plan_and_parts_never_exceed_budget():
    up = ScriptedUpstream(
        anthropic_response("plan", output=15),
        anthropic_response("A ", stop="max_tokens", output=42),
        anthropic_response("B ", stop="max_tokens", output=21),
        anthropic_response("C ", stop="max_tokens", output=11),
        anthropic_response("D.", stop="end_turn", output=11),
    )
    out = go(ANTHROPIC, BODY, up, PLAN)
    assert out.status == 200
    assert out.data["content"][0]["text"] == "A B C D."
    assert out.meta["strategy"] == "chunked"
    assert out.meta["output_tokens"] == 100
    assert caps(up) == [15, 42, 21, 11, 11]
    assert sum(caps(up)[1:]) == 85  # answer parts use exactly what is left after the plan


def test_join_spaces_after_punctuation_but_not_inside_words():
    from runway.pipeline import join

    assert join("rising,", "wages rise.") == "rising, wages rise."
    assert join("the end.", "New point") == "the end. New point"
    assert join("ne", "xt word.") == "next word."  # cut mid-word: exact
    assert join("", "start") == "start"
    assert join("a,", " b") == "a, b"  # model already added the space


def test_short_budget_skips_the_plan():
    up = ScriptedUpstream(anthropic_response("Short.", output=10))
    out = go(ANTHROPIC, {**BODY, "max_tokens": 30}, up, PLAN)
    assert out.meta["calls"] == 1
    assert out.meta["plan_tokens"] == 0
    assert out.meta["strategy"] == "none"
