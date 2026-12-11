# Runway

A local proxy between your app and the LLM API. It makes answers finish inside `max_tokens` instead of being cut off mid-sentence. The model is told the total budget and writes the answer in parts. When a part runs out, the model continues with the tokens that are left and shortens the points still to come.

The total output never exceeds your `max_tokens`. If the answer still cannot be finished, you get a 400 error that says `max_tokens` is too short, instead of a cut-off answer.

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

1. **Budget.** Runway adds to the system prompt that the whole answer must fit in `N` tokens, and that the model should plan and be concise.
2. **First part.** Runway asks for the first part with a cap of `first_share_percent` of `N` (default 50%). If the answer ends on its own, you get it back unchanged, apart from the budget instruction.
3. **Next parts.** If the part was cut off, Runway sends the model its own answer so far, plus the tokens still left. The model continues where it stopped and shortens the points still to come if needed. Each next part is capped at half of what is left. The last part gets everything that is left.
4. **Too short.** If the answer still does not finish when the budget is spent, Runway returns a 400 error. It never returns a cut-off answer.

Every part is capped by what is left, so the total output of all calls together is never more than `N`. Requests with tools, and answers that contain tool calls, refusals or pauses, pass through unchanged.

## Configuration

Settings come from defaults, then an optional `runway.yaml`, then `RUNWAY_*` environment variables. See [runway.example.yaml](runway.example.yaml).

| Setting | Env var | Default | Meaning |
|---|---|---|---|
| `finish` | `RUNWAY_FINISH` | true | Enable the parts logic; off makes Runway a transparent passthrough |
| `first_share_percent` | `RUNWAY_FIRST_SHARE_PERCENT` | 50 | Share of `max_tokens` for the first part (10-90) |
| `max_steps` | `RUNWAY_MAX_STEPS` | 4 | Maximum number of parts per request (2-10) |
| `anthropic_url` | `RUNWAY_ANTHROPIC_URL` | `https://api.anthropic.com` | Anthropic upstream |
| `openai_url` | `RUNWAY_OPENAI_URL` | `https://api.openai.com/v1` | OpenAI-compatible upstream |
| `log_file` | `RUNWAY_LOG_FILE` | `runway.log.jsonl` | Per-request log (empty to disable) |

## Logs

One JSON line per request, for example:

```json
{"ts": "...", "provider": "anthropic", "budget": 100, "strategy": "chunked", "complete": true,
 "calls": 2, "input_tokens": 300, "output_tokens": 90, "thinking_tokens": 0,
 "extra_output_tokens": 40, "latency_ms": 2140}
```

`strategy` is one of `none` (finished in one part), `chunked` (finished in later parts), `passthrough`, `failed` or `error`. `failed` means the answer could not be finished within `max_tokens`.

## Benchmark

Runs the same prompts with a tight `max_tokens`, once direct and once through Runway. It reports the cut-off rate, how often Runway gives up (400), whether an LLM judge says the main point is covered, and the extra output tokens Runway spends.

```bash
export ANTHROPIC_API_KEY=...     # required for the benchmark (or put it in a .env file)
runway start &                   # in another terminal
runway bench --model claude-haiku-5-5 --max-tokens 200 --limit 50
```

Results are written to `bench-results.json`. The 50 bundled prompts are in `src/runway/data/bench_prompts.jsonl`; use `--prompts` to supply your own.

<!-- Before/after demo: to be added after a live benchmark run with an Anthropic key. -->

## Limits

- **Streaming** is simulated in the MVP: Runway finishes the answer, then sends it as a stream. Token-by-token streaming is planned.
- **Thinking tokens count toward `max_tokens`.** Runway logs them, but does not budget for them separately.
- **The model has to cooperate.** Runway can only finish an answer that fits in `max_tokens` once the model shortens it. A long, detailed answer returns the 400 error.
- **The judge in the benchmark is an LLM.** Treat its numbers as a signal, not a verdict.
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
