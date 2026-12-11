"""The core logic: budget, reserve, and finish.

Flow for one request with max_tokens = N. The total output of all calls is never more than N:
  1. Send with cap = N - reserve (the reserve is held back for finishing).
  2. If the answer finished, return it unchanged.
  3. If it was cut off, ask for the rest in at most `reserve` tokens (finish).
  4. If it still does not finish, return a 400 error saying N is too short.
     Runway never returns a cut-off answer, and never makes more than two calls.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .prompts import continuation_prompt
from .providers import END, LENGTH, Totals

Upstream = Callable[[dict], Awaitable[httpx.Response]]

MIN_BUDGET = 8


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
    reserve = settings.reserve_percent
    first_cap = max(1, budget - (budget * reserve) // 100)
    reserve_tokens = budget - first_cap  # first_cap + reserve_tokens == budget, so the total never exceeds it

    totals = Totals()
    calls = 0

    async def call(payload: dict) -> httpx.Response:
        nonlocal calls
        calls += 1
        return await upstream(payload)

    def meta(strategy: str, complete: bool | None, first_output: int = 0) -> dict:
        return {
            "provider": provider.name,
            "budget": budget,
            "first_cap": first_cap,
            "reserve_tokens": reserve_tokens,
            "strategy": strategy,
            "complete": complete,
            "calls": calls,
            "input_tokens": totals.input_tokens,
            "output_tokens": totals.output_tokens,
            "thinking_tokens": totals.thinking_tokens,
            "extra_output_tokens": max(0, totals.output_tokens - first_output) if strategy != "none" else 0,
            "latency_ms": round((time.monotonic() - started) * 1000),
        }

    first_body = provider.set_stream(provider.set_cap(provider.add_hint(body, first_cap), first_cap), False)
    r1 = await call(first_body)
    if r1.status_code != 200:
        return Outcome(status=r1.status_code, raw=r1, meta=meta("error", False))

    d1 = r1.json()
    t1 = provider.parse(d1)
    totals.add(t1.totals)
    first_output = t1.totals.output_tokens

    if t1.stop != LENGTH:
        strategy = "none" if t1.stop == END else "passthrough"
        return Outcome(status=200, data=d1, meta=meta(strategy, t1.stop == END, first_output))

    # Finish: ask for the rest, within the reserve only.
    text = t1.text
    finish_body = provider.set_cap(
        provider.set_stream(provider.append_user(first_body, continuation_prompt(text, reserve_tokens)), False),
        reserve_tokens,
    )
    r2 = await call(finish_body)
    if r2.status_code != 200:
        return Outcome(status=r2.status_code, raw=r2, meta=meta("error", False, first_output))
    t2 = provider.parse(r2.json())
    totals.add(t2.totals)
    text += t2.text
    if t2.stop == END:
        data = provider.build(d1, text, totals)
        return Outcome(status=200, data=data, meta=meta("finish", True, first_output))

    # Still cut off, and the budget is spent. Say so instead of sending a partial answer.
    return Outcome(
        status=400,
        error=provider.error_body(
            f"max_tokens={budget} is too short for a complete answer. Runway stayed within {budget} tokens "
            "and could not finish it. Increase max_tokens."
        ),
        meta=meta("failed", False, first_output),
    )
