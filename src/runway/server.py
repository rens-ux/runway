"""HTTP server. Point your SDK's base URL at http://127.0.0.1:8787 and nothing else changes."""

from __future__ import annotations

from typing import Any, Mapping

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from . import __version__
from .config import Settings, load_settings
from .logs import RequestLogger
from .pipeline import run, should_run
from .providers import ANTHROPIC, OPENAI

# Headers that must not be copied to the upstream request.
_HOP_BY_HOP = {"host", "content-length", "accept-encoding", "connection", "transfer-encoding", "keep-alive"}


def _forward_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.lower() not in _HOP_BY_HOP}


def _unreachable(exc: Exception) -> JSONResponse:
    """Clear 502 when the upstream API cannot be reached (network, TLS, DNS)."""
    return JSONResponse(
        {"type": "error", "error": {"type": "api_error", "message": f"Runway could not reach the upstream API: {exc}"}},
        status_code=502,
    )


def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    s = settings or load_settings()
    s.validate()
    logger = RequestLogger(s.log_file)
    client = httpx.AsyncClient(timeout=httpx.Timeout(600.0), transport=transport)

    app = FastAPI(title="Runway", version=__version__)
    app.state.settings = s

    async def handle(request: Request, provider: Any) -> Response:
        body = await request.json()
        headers = _forward_headers(request.headers)
        url = f"{provider.base_url(s)}{provider.path}"
        wants_stream = bool(body.get("stream"))

        if not should_run(provider, body, s):
            if wants_stream:
                upstream_resp = await client.send(
                    client.build_request("POST", url, headers=headers, json=body), stream=True
                )
                return StreamingResponse(
                    upstream_resp.aiter_raw(),
                    status_code=upstream_resp.status_code,
                    media_type=upstream_resp.headers.get("content-type", "text/event-stream"),
                    background=BackgroundTask(upstream_resp.aclose),
                )
            upstream_resp = await client.post(url, headers=headers, json=body)
            return Response(
                upstream_resp.content,
                status_code=upstream_resp.status_code,
                media_type=upstream_resp.headers.get("content-type"),
            )

        async def upstream(payload: dict) -> httpx.Response:
            return await client.post(url, headers=headers, json=payload)

        try:
            outcome = await run(provider, body, upstream, s)
        except httpx.HTTPError as exc:
            return _unreachable(exc)
        logger.log(outcome.meta)

        if outcome.data is not None:
            if wants_stream:
                # MVP: the answer is complete before streaming starts, so it is sent as one stream.
                return StreamingResponse(
                    iter([provider.to_sse(outcome.data).encode("utf-8")]), media_type="text/event-stream"
                )
            return JSONResponse(outcome.data)
        if outcome.raw is not None:
            return Response(
                outcome.raw.content,
                status_code=outcome.raw.status_code,
                media_type=outcome.raw.headers.get("content-type"),
            )
        return JSONResponse(outcome.error, status_code=outcome.status)

    @app.post("/v1/messages")
    async def messages(request: Request) -> Response:
        return await handle(request, ANTHROPIC)

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Response:
        return await handle(request, OPENAI)

    @app.get("/")
    @app.get("/healthz")
    async def healthz() -> dict:
        # Answered locally: probes of the base URL must not be forwarded upstream.
        return {"ok": True, "service": "runway", "version": __version__}

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def passthrough(path: str, request: Request) -> Response:
        # Any other route (for example GET /v1/models) goes to the Anthropic upstream unchanged.
        url = f"{s.anthropic_url.rstrip('/')}/{path}"
        if request.url.query:
            url += f"?{request.url.query}"
        try:
            upstream_resp = await client.request(
                request.method,
                url,
                headers=_forward_headers(request.headers),
                content=await request.body(),
            )
        except httpx.HTTPError as exc:
            return _unreachable(exc)
        return Response(
            upstream_resp.content,
            status_code=upstream_resp.status_code,
            media_type=upstream_resp.headers.get("content-type"),
        )

    return app
