# Runway

A local proxy between your app and the LLM API. It makes answers finish inside `max_tokens` instead of being cut off mid-sentence. It never trims an answer. When an answer would run out of room, Runway asks the model to finish the last point, or to rewrite the answer shorter, so the user always gets a complete answer.

> **Status: MVP.** Anthropic Messages and OpenAI-compatible Chat Completions are supported. Streaming is simulated (the complete answer is sent as a stream after it is finished). See [Limits](#limits).

## Install

```bash
pip install -e .            # from a clone, for now
runway start               # listens on http://127.0.0.1:8787
```

Then point your SDK's base URL at Runway:

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:8787    # Anthropic SDKs
export OPENAI_BASE_URL=http://127.0.0.1:8787/v1    # OpenAI-compatible SDKs
```

Nothing else in your app changes.

## How it works

For a request with `max_tokens = N`:

1. **Budget.** Runway adds a short instruction to the system prompt: you have about `N` tokens, plan the answer to end within that budget, and be concise rather than incomplete.
2. **Reserve.** Runway sends the request with `N - reserve` (default: 85% of `N`) as the cap. The reserve is held back.
3. **Finish.** If the answer was cut off, Runway makes a short follow-up call. It asks the model to write only the rest, in at most the reserve, and appends that text to the partial answer.
4. **Compress.** If the answer is still cut off, Runway asks for a complete answer of about 70% of `N`, keeping every key point.
5. **Never a cut answer.** If nothing finishes, Runway returns an error (HTTP 502) instead of a truncated answer.

Answers that finish on their own are returned byte-for-byte as the upstream sent them, apart from the budget instruction. Requests with tools, and answers that contain tool calls, refusals or pauses, pass through unchanged.

## Configuration

Settings come from defaults, then an optional `runway.yaml`, then `RUNWAY_*` environment variables. See [runway.example.yaml](runway.example.yaml).

| Setting | Env var | Default | Meaning |
|---|---|---|---|
| `reserve_percent` | `RUNWAY_RESERVE_PERCENT` | 15 | Share of `max_tokens` held back for finishing (0-89) |
| `finish` | `RUNWAY_FINISH` | true | Enable the finish strategy |
| `compress` | `RUNWAY_COMPRESS` | true | Enable the compress strategy |
| `compress_target_percent` | `RUNWAY_COMPRESS_TARGET_PERCENT` | 70 | Target length for compression (10-100) |
| `anthropic_url` | `RUNWAY_ANTHROPIC_URL` | `https://api.anthropic.com` | Anthropic upstream |
| `openai_url` | `RUNWAY_OPENAI_URL` | `https://api.openai.com/v1` | OpenAI-compatible upstream |
| `log_file` | `RUNWAY_LOG_FILE` | `runway.log.jsonl` | Per-request log (empty to disable) |

Turn both `finish` and `compress` off to make Runway a transparent passthrough.

## Logs

One JSON line per request, for example:

```json
{"ts": "...", "provider": "anthropic", "budget": 100, "first_cap": 85, "reserve_tokens": 15,
 "strategy": "finish", "complete": true, "calls": 2, "output_tokens": 97,
 "extra_output_tokens": 12, "thinking_tokens": 0, "latency_ms": 2140}
```

`strategy` is one of `none`, `finish`, `compress`, `passthrough`, `failed` or `error`.

## Benchmark

Runs the same prompts with a tight `max_tokens`, once direct and once through Runway. It reports the cut-off rate, whether an LLM judge says the main point is covered, and the extra output tokens Runway spends.

```bash
export ANTHROPIC_API_KEY=...     # required for the benchmark
runway start &                   # in another terminal
runway bench --model claude-haiku-5-5 --max-tokens 120 --limit 50
```

Results are written to `bench-results.json`. The 50 bundled prompts are in `src/runway/data/bench_prompts.jsonl`; use `--prompts` to supply your own.

<!-- Before/after demo: to be added after a live benchmark run with an Anthropic key. -->

## Limits

- **Streaming** is simulated in the MVP: Runway finishes the answer, then sends it as a stream. Token-by-token streaming is planned.
- **Thinking tokens count toward `max_tokens`.** Runway logs them, but it does not budget for them separately yet.
- **The judge in the benchmark is an LLM.** Treat its numbers as a signal, not a verdict.
- **Finish is not free.** A follow-up call costs extra input and output tokens. The log records them.
- **Single choice only.** OpenAI requests with `n > 1` pass through unchanged.

## Development

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

## License

MIT
