"""Benchmark: same prompts, same tight max_tokens, with and without Runway.

Measures:
  - how often the answer is cut off (stop_reason == "max_tokens")
  - whether the main point is covered (LLM judge, YES/NO)
  - extra output tokens Runway spends
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

DEFAULT_PROMPTS = Path(__file__).parent / "data" / "bench_prompts.jsonl"

JUDGE_TEMPLATE = (
    "You are grading an answer. Question:\n<question>\n{question}\n</question>\n\n"
    "Answer:\n<answer>\n{answer}\n</answer>\n\n"
    "Does the answer cover the main point the question asks for, with no key part missing? "
    "Reply with exactly YES or NO."
)


def load_prompts(path: str | None, limit: int) -> list[str]:
    source = Path(path) if path else DEFAULT_PROMPTS
    prompts = []
    with source.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                prompts.append(json.loads(line)["prompt"])
    return prompts[:limit]


def _answer_text(data: dict) -> str:
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _headers() -> dict[str, str]:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    return {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}


async def _ask(client: httpx.AsyncClient, base: str, model: str, prompt: str, max_tokens: int) -> tuple[int, dict[str, Any]]:
    """Returns (status, body). A 400 from Runway is a result (answer too short), not an error."""
    resp = await client.post(
        f"{base.rstrip('/')}/v1/messages",
        headers=_headers(),
        json={"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]},
    )
    try:
        body = resp.json()
    except ValueError:
        body = {}
    return resp.status_code, body


async def _judge(client: httpx.AsyncClient, base: str, judge_model: str, question: str, answer: str) -> bool:
    if not answer.strip():
        return False  # nothing to judge: Runway returned no answer
    # Room for hidden thinking first: a tiny limit leaves no text, which would count as NO.
    _, data = await _ask(client, base, judge_model, JUDGE_TEMPLATE.format(question=question, answer=answer), 300)
    return _answer_text(data).strip().upper().startswith("YES")


async def run_benchmark(
    proxy_url: str,
    model: str,
    judge_model: str,
    max_tokens: int,
    limit: int,
    prompts_path: str | None,
    out_path: str,
    anthropic_url: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    prompts = load_prompts(prompts_path, limit)
    rows: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=600.0, transport=transport) as client:
        for prompt in prompts:
            d_status, direct = await _ask(client, anthropic_url, model, prompt, max_tokens)
            if d_status != 200:
                raise RuntimeError(f"direct API call failed with HTTP {d_status}: {direct}")
            p_status, proxied = await _ask(client, proxy_url, model, prompt, max_tokens)
            # Runway answers 400 when it cannot finish within max_tokens: count it, do not crash.
            runway_gave_up = p_status == 400
            if p_status not in (200, 400):
                raise RuntimeError(f"Runway returned HTTP {p_status}: {proxied}")

            direct_text = _answer_text(direct)
            proxied_text = "" if runway_gave_up else _answer_text(proxied)
            rows.append(
                {
                    "prompt": prompt,
                    "direct_cut_off": direct.get("stop_reason") == "max_tokens",
                    "proxy_cut_off": (not runway_gave_up) and proxied.get("stop_reason") == "max_tokens",
                    "proxy_gave_up": runway_gave_up,
                    "direct_covered": await _judge(client, anthropic_url, judge_model, prompt, direct_text),
                    "proxy_covered": await _judge(client, anthropic_url, judge_model, prompt, proxied_text),
                    "direct_output_tokens": direct.get("usage", {}).get("output_tokens", 0),
                    "proxy_output_tokens": 0 if runway_gave_up else proxied.get("usage", {}).get("output_tokens", 0),
                    "direct_answer": direct_text,
                    "proxy_answer": proxied_text,
                    "proxy_error": proxied.get("error", {}).get("message") if runway_gave_up else None,
                }
            )

    n = len(rows) or 1
    # Only rows where Runway returned an answer; a 400 has no output to compare.
    answered = [r for r in rows if not r["proxy_gave_up"]]
    avg_extra = (
        sum(r["proxy_output_tokens"] - r["direct_output_tokens"] for r in answered) / len(answered)
        if answered
        else None
    )
    summary = {
        "prompts": len(rows),
        "max_tokens": max_tokens,
        "model": model,
        "judge_model": judge_model,
        "direct_cut_off_rate": sum(r["direct_cut_off"] for r in rows) / n,
        "proxy_cut_off_rate": sum(r["proxy_cut_off"] for r in rows) / n,
        "proxy_gave_up_rate": sum(r["proxy_gave_up"] for r in rows) / n,
        "direct_covered_rate": sum(r["direct_covered"] for r in rows) / n,
        "proxy_covered_rate": sum(r["proxy_covered"] for r in rows) / n,
        "avg_extra_output_tokens": avg_extra,
        "answered_prompts": len(answered),
    }
    lines = [
        f"Prompts: {summary['prompts']}  max_tokens: {max_tokens}  model: {model}",
        f"Cut off        direct {summary['direct_cut_off_rate']:.0%}   runway {summary['proxy_cut_off_rate']:.0%}",
        f"Runway 400 (too short, no answer)  {summary['proxy_gave_up_rate']:.0%}",
        f"Main point ok  direct {summary['direct_covered_rate']:.0%}   runway {summary['proxy_covered_rate']:.0%}",
        (
            f"Avg extra output tokens (answered prompts only, {summary['answered_prompts']}): "
            f"{summary['avg_extra_output_tokens']:.1f}"
            if summary["avg_extra_output_tokens"] is not None
            else "Avg extra output tokens: n/a (Runway answered no prompt)"
        ),
        f"Full results: {out_path}",
    ]
    summary_text = "\n".join(lines)
    Path(out_path).write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    return {"summary": summary, "rows": rows, "summary_text": summary_text}
