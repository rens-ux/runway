"""The core logic: budget, reserve, finish, and compress.

Flow for one request with max_tokens = N:
  1. Send with cap = N - reserve (the reserve is held back for finishing).
  2. If the answer finished, return it unchanged.
  3. If it was cut off, ask for the rest in at most `reserve` tokens (finish).
  4. If that is still cut off, ask for a complete, shorter answer (compress).
  5. If nothing finishes, return an error. Runway never returns a cut-off answer.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .prompts import compress_prompt, continuation_prompt
from .providers import END, LENGTH, Totals

Upstream = Callable[[dict], Awaitable[httpx.Response]]

MIN_BUDGET = 8
INCOMPLETE_MESSAGE = "Runway could not produce a complete answer within the token budget."


@dataclass
class Outcome:
    status: int
    data: dict | None = None  # final JSON body to return to the client
    raw: httpx.Response | None = None  # upstream error, relayed untouched
    error: dict | None = None  # Runway's own error body
    meta: dict = field(default_factory=dict)


def should_run(provider: Any, body: dict, settings: Settings) -> bool:
    """False means the request goes through unchanged (transparent passthrough)."""
    if not (settings.finish or settings.compress):
        return False
    budget = provider.budget(body)
    return budget is not None and budget >= MIN_BUDGET and provider.supported(body)


async def run(provider: Any, body: dict, upstream: Upstream, settings: Settings) -> Outcome:
    started = time.monotonic()
    budget = provider.budget(body)
    reserve = settings.reserve_percent if settings.finish else 0
    first_cap = max(1, budget - (budget * reserve) // 100)
    reserve_tokens = budget - first_cap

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

    # Step 3: finish. Ask for the rest in the reserved budget.
    text = t1.text
    if settings.finish and reserve_tokens >= 1:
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

    # Step 4: compress. Ask for a complete, shorter answer within the full budget.
    if settings.compress:
        target = max(1, budget * settings.compress_target_percent // 100)
        question = provider.user_text(body)
        for attempt in dict.fromkeys([target, max(1, target // 2)]):
            compress_body = provider.set_cap(
                provider.set_stream(provider.with_user_prompt(body, compress_prompt(question, text, attempt)), False),
                budget,
            )
            r3 = await call(compress_body)
            if r3.status_code != 200:
                return Outcome(status=r3.status_code, raw=r3, meta=meta("error", False, first_output))
            t3 = provider.parse(r3.json())
            totals.add(t3.totals)
            if t3.stop == END:
                data = provider.build(d1, t3.text, totals)
                return Outcome(status=200, data=data, meta=meta("compress", True, first_output))

    # Nothing finished within budget. Never send a cut-off answer.
    return Outcome(
        status=502,
        error=provider.error_body(INCOMPLETE_MESSAGE),
        meta=meta("failed", False, first_output),
    )
