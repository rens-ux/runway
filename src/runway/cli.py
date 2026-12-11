"""Command line: `runway start` and `runway bench`."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from .config import load_dotenv_file, load_settings


def main(argv: list[str] | None = None) -> int:
    load_dotenv_file(".env")  # ANTHROPIC_API_KEY etc. from a local .env, if present
    parser = argparse.ArgumentParser(prog="runway", description="Finish LLM answers within max_tokens.")
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="run the proxy")
    start.add_argument("--config", help="path to a YAML config file")
    start.add_argument("--host")
    start.add_argument("--port", type=int)

    bench = sub.add_parser("bench", help="compare answers with and without Runway")
    bench.add_argument("--config", help="path to a YAML config file")
    bench.add_argument("--model", default="claude-haiku-5-5", help="model for the answers")
    bench.add_argument("--judge-model", default="claude-haiku-5-5", help="model for the LLM judge")
    bench.add_argument("--max-tokens", type=int, default=120, help="tight max_tokens used for both runs")
    bench.add_argument("--limit", type=int, default=50, help="number of prompts to run")
    bench.add_argument("--prompts", help="JSONL file with {\"prompt\": ...} lines (default: bundled 50)")
    bench.add_argument("--proxy", default="http://127.0.0.1:8787", help="running Runway proxy URL")
    bench.add_argument("--out", default="bench-results.json")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Keep the HTTP client's per-call "HTTP Request: ..." lines out of the console; Runway logs its own.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if args.command == "start":
        import uvicorn

        from .server import create_app

        settings = load_settings(args.config)
        if args.host:
            settings.host = args.host
        if args.port:
            settings.port = args.port
        settings.validate()
        print(f"Runway listening on http://{settings.host}:{settings.port}  (Ctrl+C to stop)", flush=True)
        uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")
        return 0

    from .bench import run_benchmark

    settings = load_settings(args.config)
    results = asyncio.run(
        run_benchmark(
            proxy_url=args.proxy,
            model=args.model,
            judge_model=args.judge_model,
            max_tokens=args.max_tokens,
            limit=args.limit,
            prompts_path=args.prompts,
            out_path=args.out,
            anthropic_url=settings.anthropic_url,
        )
    )
    print(results["summary_text"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
