"""Application factory (F12). ``backend.app.api:app`` is the ASGI app (``uvicorn backend.app.api:app``).

* ``/api/v1/...``: versioned API, C11 conventions
* legacy routes (``/health``, ``/operations``, ``/models``, ``/documents*``): unchanged, see ``legacy.py``
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.app.api import legacy
from backend.app.api.errors import install_error_handlers
from backend.app.api.middleware import CorrelationIdMiddleware
from backend.app.api.static_web import install_web, web_dist_from_environment
from backend.app.api.v1 import router as v1_router
from backend.app.core.runtime import ApiRuntime, runtime_from_environment
from common.version import app_version


def create_app(runtime: ApiRuntime | Callable[[], ApiRuntime] | None = None) -> FastAPI:
    """Build the app. ``runtime`` may be an instance (tests) or a factory; the default factory
    reads the environment on the first request that needs it (nothing happens at import)."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        if (
            cache
        ):  # stop the job queue: running segments finish, queued jobs stay queued
            cache[0].close()

    app = FastAPI(
        title="Agentic AI CAD Automation API",
        description="API for CAD automation using FreeCAD.",
        version=app_version(),
        lifespan=lifespan,
    )
    cache: list[ApiRuntime] = []
    provider = (
        runtime
        if callable(runtime)
        else (lambda: runtime)
        if runtime is not None
        else runtime_from_environment
    )

    def get_runtime() -> ApiRuntime:
        if not cache:
            cache.append(provider())  # type: ignore[operator]
        return cache[0]

    app.state.get_runtime = get_runtime
    app.add_middleware(CorrelationIdMiddleware)
    install_error_handlers(app)
    app.include_router(legacy.router)
    app.include_router(v1_router)
    web_dist = web_dist_from_environment()
    if web_dist is not None:  # F31: optional, added last so no API route is shadowed
        install_web(app, web_dist)
    return app
