"""Serve the built web app from the API (F31, container and single-process deployments).

Off unless ``CADSTUDIO_WEB_DIST`` names a folder holding ``index.html`` (the output of ``npm run build`` in
``apps/web``). The web app calls ``/api/v1`` on its own origin, so no proxy is needed. The rules match the desktop
gateway: ``/api/**`` is never answered with the app shell, a missing asset is a 404, unknown deep links get
``index.html``, files outside the folder are never read.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from common.errors import ErrorCode

WEB_DIST_ENV = "CADSTUDIO_WEB_DIST"
_NOSNIFF = {"X-Content-Type-Options": "nosniff"}


class WebDistError(RuntimeError):
    """The configured web folder is unusable. The message names the variable and the fix, not a server path."""


def web_dist_from_environment() -> Path | None:
    """The folder named by ``CADSTUDIO_WEB_DIST``, or None when the variable is unset or empty."""
    value = os.environ.get(WEB_DIST_ENV, "").strip()
    return Path(value) if value else None


def _not_found() -> JSONResponse:
    body = {
        "error": {
            "code": ErrorCode.NOT_FOUND.value,
            "message": "Not found.",
            "correlation_id": None,
            "retryable": False,
        }
    }
    return JSONResponse(body, status_code=404)


def install_web(app: FastAPI, dist: Path) -> None:
    """Add the static routes last, so every API route wins. Raises ``WebDistError`` if ``index.html`` is missing."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise WebDistError(
            f"{WEB_DIST_ENV} is set but the folder has no index.html. "
            "Build the web app (cd apps/web && npm ci && npm run build) or unset the variable."
        )

    async def static(request: Request) -> Response:
        relative = request.path_params.get("path", "")
        if relative == "api" or relative.startswith("api/"):
            return _not_found()
        target = (root / relative).resolve() if relative else index
        if target.is_file() and root in target.parents:
            cache = (
                "no-cache"
                if target.name == "index.html"
                else "public, max-age=31536000, immutable"
            )
            return FileResponse(target, headers={"Cache-Control": cache, **_NOSNIFF})
        if "." in Path(relative).name:  # a missing asset is a 404, not the app shell
            return _not_found()
        return FileResponse(index, headers={"Cache-Control": "no-cache", **_NOSNIFF})

    app.add_api_route("/", static, methods=["GET", "HEAD"], include_in_schema=False)
    app.add_api_route(
        "/{path:path}", static, methods=["GET", "HEAD"], include_in_schema=False
    )
