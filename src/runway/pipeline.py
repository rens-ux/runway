"""Budget-aware answers: the whole answer must fit in max_tokens.

  1. Plan (optional): the model gets the total budget and lists the points with a word budget
     each. This is a short call capped at plan_percent of max_tokens. The plan is not returned.
  2. Parts: the model writes the answer. The first part gets a share of what is left after the
     plan (default 50%). The plan is shown to the model in every part.
  3. If a part ends on its own, the answer is done.
  4. If a part was cut off, the next part gets the model's own answer so far, the tokens still
     left, and the plan. It continues and keeps the points still to come within the tokens left.
  5. Every call's cap is at most the tokens left, so the total output never exceeds max_tokens.
     The last part gets everything that is left.
  6. If the answer still does not finish when the budget is spent, return a 400 error.
     Runway never returns a cut-off answer.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .prompts import part_prompt, plan_prompt
from .providers import END, LENGTH, OTHER, Totals

Upstream = Callable[[dict], Awaitable[httpx.Response]]

MIN_BUDGET = 8
PLAN_MIN_BUDGET = 40  # below this, a plan would take too much of the budget


def join(text: str, more: str) -> str:
    """Join two parts of the answer. Parts are cut at a token limit, so they are joined exactly,
    with one exception: a part that ends with a comma, period or similar and is followed by a
    word gets a space. Without it the words run together, e.g. "rising,wages"."""
    if text and more and text[-1] in ",.;:!?" and more[0].isalpha():
        return text + " " + more
    return text + more


@dataclass
class Outcome:
    status: int
    data: dict | None = None  # final JSON body to return to the client
    raw: httpx.Response | None = None  # upstream error, relayed untouched
    error: dict | None = None  # Runway's own error body
    meta: dict = field(default_factory=dict)


def should_run(provider: Any, body: dict, settings: Settings) -> bool:
    """False means the request goes through unchanged (transparent passthrough)."""
    if not settings.finish:
        return False
    budget = provider.budget(body)
    return budget is not None and budget >= MIN_BUDGET and provider.supported(body)


async def run(provider: Any, body: dict, upstream: Upstream, settings: Settings) -> Outcome:
    started = time.monotonic()
    budget = provider.budget(body)
    hinted = provider.add_hint(body, budget)

    totals = Totals()
    calls = 0
    plan_tokens = 0
    parts = 0
    first_output = 0
    first_data: dict | None = None
    text = ""
    seams: list[str] = []

    def meta(strategy: str, complete: bool | None) -> dict:
        return {
            "provider": provider.name,
            "budget": budget,
            "strategy": strategy,
            "complete": complete,
            "calls": calls,
            "plan_tokens": plan_tokens,
            "seams": seams,
            "input_tokens": totals.input_tokens,
            "output_tokens": totals.output_tokens,
            "thinking_tokens": totals.thinking_tokens,
            "extra_output_tokens": max(0, totals.output_tokens - first_output),
            "latency_ms": round((time.monotonic() - started) * 1000),
        }

    plan = ""
    if settings.plan and budget >= PLAN_MIN_BUDGET:
        plan_cap = max(8, budget * settings.plan_percent // 100)
        plan_body = provider.set_stream(
            provider.set_cap(provider.append_user(hinted, plan_prompt(budget, plan_cap)), plan_cap),
            False,
        )
        calls += 1
        resp = await upstream(plan_body)
        if resp.status_code != 200:
            return Outcome(status=resp.status_code, raw=resp, meta=meta("error", False))
        plan_turn = provider.parse(resp.json())
        totals.add(plan_turn.totals)
        plan_tokens = plan_turn.totals.output_tokens
        if plan_turn.stop == OTHER:
            return Outcome(status=502, error=provider.error_body("Runway got an unexpected reply while planning the answer."),
                           meta=meta("error", False))
        plan = plan_turn.text.strip()

    for index in range(settings.max_steps):
        remaining = budget - totals.output_tokens
        if remaining <= 0:
            break
        if index == 0:
            cap = max(1, remaining * settings.first_share_percent // 100)
        elif index == settings.max_steps - 1:
            cap = remaining  # last part: everything that is left
        else:
            cap = max(1, remaining // 2)
        cap = min(cap, remaining)

        part_body = provider.set_stream(
            provider.set_cap(provider.append_user(hinted, part_prompt(text, remaining, cap, plan)), cap),
            False,
        )
        calls += 1
        parts += 1
        resp = await upstream(part_body)
        if resp.status_code != 200:
            return Outcome(status=resp.status_code, raw=resp, meta=meta("error", False))

        data = resp.json()
        turn = provider.parse(data)
        totals.add(turn.totals)

        if index == 0:
            first_data = data
            first_output = turn.totals.output_tokens
            if turn.stop == OTHER:  # tool call, refusal, pause: not a text answer
                return Outcome(status=200, data=data, meta=meta("passthrough", None))

        if turn.stop == OTHER:
            return Outcome(status=502, error=provider.error_body("Runway got an unexpected reply while continuing the answer."),
                           meta=meta("error", False))

        if text and turn.text:
            seams.append(text[-30:] + " | " + turn.text[:30])  # for checking joins in the log
        text = join(text, turn.text)
        if turn.stop == END:
            if parts == 1 and not plan_tokens:
                return Outcome(status=200, data=data, meta=meta("none", True))
            strategy = "chunked" if parts > 1 else "planned"
            return Outcome(status=200, data=provider.build(first_data, text, totals), meta=meta(strategy, True))
        # LENGTH: this part hit its cap. The loop continues with the tokens still left.

    return Outcome(
        status=400,
        error=provider.error_body(
            f"max_tokens={budget} is too short for a complete answer. Runway stayed within {budget} tokens "
            "and could not finish it. Increase max_tokens."
        ),
        meta=meta("failed", False),
    )
