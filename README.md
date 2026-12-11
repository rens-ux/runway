# Runway

Runway is a small program that runs on your own computer. Your app talks to Runway instead of talking to the AI company directly. Runway then passes the request on, and tries to make sure the answer is **complete** when it comes back.

> **Status: early prototype (MVP).** It works, but it has not yet been proven to help on real answers. See [What it does not do](#what-it-does-not-do).

---

## The problem, in plain words

When you ask an AI a question through code, you set a limit called `max_tokens`. A token is roughly a short word or part of a word. When the AI reaches that limit, it **stops in the middle of a sentence**. Your app receives half an answer and has no way to know it was cut off, unless it checks a field called `stop_reason`.

Runway tries to fix that: the AI should write a complete answer that fits inside the limit.

## What Runway does

Think of it as a middleman:

```
Your app  --->  Runway (on your computer, port 8787)  --->  The AI company
Your app  <---  Runway                                <---  The AI company
```

1. Runway tells the AI: "the whole answer must fit in N tokens, so plan it and be concise."
2. **Plan:** it asks for a short plan first: the points to cover, with a word budget for each. This uses about 15% of N, and the plan is not sent to you.
3. It asks for the first part of the answer, following the plan, using about half of what is left.
4. If the answer is finished, you get it back. Done.
5. If the answer was cut off, Runway sends the AI its own text so far, the plan, and says: "you have X tokens left, finish the answer and keep to the plan's word budgets."
6. It repeats this a few times if needed, always with fewer tokens left.
7. If it still is not finished when the tokens run out, you get an error message instead of a cut-off answer.

**The total output is never more than the limit you set.** Runway never spends more tokens than your `max_tokens`.

## What Runway does NOT do

- **It does not save money.** The AI still writes the same kind of answer. Runway adds extra requests, and those can cost more input tokens.
- **It does not make answers shorter on its own.** It only works if the AI follows the instruction to be concise. On our first tests it did not yet manage that for long answers.
- **It does not change your app.** You only change one address (see below).

When is it useful? When a cut-off answer is worse than a short complete one: a small chat window, a voice reply, a text message, or any place with very little space.

---

## Before you start: what you need

- **Windows, macOS or Linux** with **Python 3.10 or newer**. Check with `python --version` in a terminal.
- **Git**, to download the project. Check with `git --version`.
- **An Anthropic API key.** You get it from the Anthropic console. It looks like `sk-ant-...`. Treat it like a password: never post it, and never commit it to git.

A **terminal** is the program where you type commands. On Windows, use PowerShell. Everything below is typed in the terminal.

---

## Step 1: download Runway

```powershell
git clone https://github.com/rens-ux/runway.git
cd runway
```

`git clone` copies the project to your computer. `cd runway` moves you into that folder. Every command from here on is run **inside the `runway` folder**.

## Step 2: install Runway

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -e .
```

- `python -m venv .venv` creates a private box for this project, so it does not interfere with other programs.
- `.\.venv\Scripts\activate` turns that box on. You will see `(.venv)` at the start of the line. Do this again each time you open a new terminal.
- `pip install -e .` installs Runway into that box.

On macOS or Linux, use `source .venv/bin/activate` instead.

## Step 3: put your API key in a file

Create a file named `.env` in the `runway` folder. Put one line in it:

```
ANTHROPIC_API_KEY=sk-ant-your-key-here
```

Replace `sk-ant-your-key-here` with your real key. Runway reads this file when it starts. The file is listed in `.gitignore`, so git will not upload it.

> **Note:** Runway reads `.env`. Your own scripts (like the test script below) do **not** read `.env` automatically. For those, set the key in the terminal instead: `$env:ANTHROPIC_API_KEY = "sk-ant-your-key-here"`.

## Step 4: start Runway

```powershell
runway start
```

You should see:

```
Runway listening on http://127.0.0.1:8787  (Ctrl+C to stop)
```

**Leave this terminal open.** Runway runs as long as this window is open. Stop it with **Ctrl+C**.

To check that it works, open a browser at `http://127.0.0.1:8787/`. You should see `{"ok":true,"service":"runway",...}`.

## Step 5: point your app at Runway

Your app needs to send its requests to Runway instead of the AI company. You do that by changing the **base URL**. Your API key stays the same.

In a **second** terminal:

```powershell
$env:ANTHROPIC_BASE_URL = "http://127.0.0.1:8787"
```

For apps that use the OpenAI format, use:

```powershell
$env:OPENAI_BASE_URL = "http://127.0.0.1:8787/v1"
```

Apps started from this terminal now send their requests through Runway. Apps started elsewhere do not.

## Step 6: try it with a small script

Save this as `test_runway.py` in the `runway` folder:

```python
import anthropic

client = anthropic.Anthropic(base_url="http://127.0.0.1:8787")

msg = client.messages.create(
    model="claude-haiku-5-5",
    max_tokens=200,
    messages=[{"role": "user", "content": "Explain how a hash map handles collisions."}],
)

print("stop_reason:", msg.stop_reason)
print("output_tokens:", msg.usage.output_tokens)
print(msg.content[0].text)
```

Run it in the second terminal, with your key set in that terminal:

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-your-key-here"
python test_runway.py
```

You will get one of two results:

- **A complete answer**, with `stop_reason: end_turn`. Runway did its job.
- **An error** that says `max_tokens=200 is too short for a complete answer`. The AI could not fit the answer in 200 tokens, so Runway did not send a cut-off answer. Try a higher number, like 400.

## Reading the log

Runway writes one line per request to `runway.log.jsonl`, in the `runway` folder. Open it with:

```powershell
Get-Content runway.log.jsonl -Tail 1
```

Important fields:

| Field | Meaning |
|---|---|
| `budget` | The `max_tokens` your app asked for |
| `strategy` | `none` = finished in one part. `chunked` = needed more parts. `failed` = could not finish within the budget. `passthrough` = sent unchanged (for example, a tool call) |
| `complete` | `true` if the answer was finished |
| `calls` | How many requests Runway sent to the AI |
| `output_tokens` | Total tokens the AI wrote, across all parts. Never more than `budget` |
| `extra_output_tokens` | Tokens used beyond the first part |

## Running the benchmark

The benchmark compares the same questions asked directly and through Runway. It answers three things:

1. How often is the answer cut off?
2. How often does Runway give up (the 400 error)?
3. Does a judge AI think the main point is covered?

With Runway running in one terminal, and your key in `.env`, run this in another:

```powershell
runway bench --max-tokens 200 --limit 10
```

It prints a short summary and writes details to `bench-results.json`. Each run costs a little money, because it makes real requests.

Use `--max-tokens 800` to see how it behaves when answers have room to finish.

## Settings

You can change Runway's behaviour without touching the code. Create a file called `runway.yaml` in the `runway` folder (see `runway.example.yaml`), or set an environment variable.

| Setting | Default | What it does |
|---|---|---|
| `finish` | `true` | Turns the parts logic on. `false` makes Runway a plain passthrough |
| `plan` | `true` | Ask for a short plan before the answer (one extra call) |
| `plan_percent` | `15` | How much of the budget the plan may use (5-40) |
| `first_share_percent` | `50` | How much of what is left after the plan the first part may use |
| `max_steps` | `4` | Maximum number of parts per request |
| `log_file` | `runway.log.jsonl` | Where the log is written. Empty = no log |

Environment variables use the prefix `RUNWAY_`, for example `RUNWAY_MAX_STEPS=3`.

## Troubleshooting

**"Could not resolve authentication method" or `401`**
Your key is not set in the terminal where the script runs. Set it with `$env:ANTHROPIC_API_KEY = "..."`, or check your `.env` file.

**`400` with "is too short for a complete answer"**
This is by design. The answer did not fit in your `max_tokens`, so Runway returned an error instead of a cut-off answer. Increase `max_tokens`, or ask the AI for a shorter answer.

**`502` with "could not reach the upstream API"**
Runway cannot reach Anthropic. Check your internet connection and whether a firewall or proxy is blocking it.

**`runway` is not recognized**
Your virtual environment is not active. Run `.\.venv\Scripts\activate` in that terminal, then try again.

**The `(.venv)` prefix is missing**
Activate the environment again (step 2). It is needed every time you open a new terminal.

## What it does not do

- It is **not** a tool for saving money on AI.
- It does **not** yet stream answers word by word. The full answer comes at once.
- It does **not** yet prove that the AI reliably writes shorter answers. The benchmark is how you check that.
- It only handles **text answers**. Requests with tools pass straight through.
- It handles **Anthropic Messages** and **OpenAI Chat Completions** only.

## Project files

| File | What it is |
|---|---|
| `src/runway/server.py` | The local web server that receives your app's requests |
| `src/runway/pipeline.py` | The logic: splitting the answer into parts and checking the budget |
| `src/runway/providers.py` | Knows how the Anthropic and OpenAI formats look |
| `src/runway/prompts.py` | The instructions Runway sends to the AI |
| `src/runway/bench.py` | The benchmark |
| `tests/` | Automatic tests. Run them with `pytest` |

## Development

```powershell
pip install -e ".[dev]"
pytest
```

All tests should pass. They use a fake AI, so they cost nothing.

## License

MIT
