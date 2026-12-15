"""Helpers for the desktop shell tests: a real uvicorn upstream on loopback and a tiny built web app."""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

from apps.desktop.gateway import bind_loopback


def make_dist(folder: Path) -> Path:
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(
        "<!doctype html><title>CAD Studio</title><div id=root></div>", encoding="utf-8"
    )
    (folder / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (folder.parent / "secret.txt").write_text("outside", encoding="utf-8")
    return folder


def upstream_app() -> Starlette:
    async def echo(request: Request) -> JSONResponse:
        body = await request.body()
        return JSONResponse(
            {
                "method": request.method,
                "query": request.url.query,
                "length": len(body),
                "authorization": request.headers.get("authorization"),
                "origin": request.headers.get("origin"),
                "path": request.url.path,
            },
            headers={"X-Upstream": "yes", "Set-Cookie": "a=b"},
        )

    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "service": "stub", "api_version": "v1"})

    async def teapot(_request: Request) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "NOT_FOUND", "message": "nope", "retryable": False}},
            status_code=404,
        )

    async def ws_echo(ws: WebSocket) -> None:
        await ws.accept()
        first = await ws.receive_text()
        await ws.send_text(f"echo:{first}:{ws.url.query}")
        await ws.close(code=1000)

    return Starlette(
        routes=[
            Route("/api/v1/health", health),
            Route("/api/v1/echo", echo, methods=["GET", "POST"]),
            Route("/api/v1/missing", teapot),
            WebSocketRoute("/api/v1/ws/echo", ws_echo),
        ]
    )


@contextmanager
def serve(app):  # noqa: ANN001, ANN201
    sock, info = bind_loopback(0)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{info.port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
