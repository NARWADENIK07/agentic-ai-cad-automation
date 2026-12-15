"""Live job events over WebSocket (F13, ADR D-024).

`/api/v1/ws/jobs/{job_id}?after=<sequence>`: sends every C10 event with a higher sequence as one
JSON text message, then new events as they are written. Closes (1000) after `completed`, `failed`
or `cancelled`; `approval_required` keeps it open. Reconnect with the last sequence you received
and nothing is missed or repeated. An unknown job, or one of a project you are not in, gets one
`{"error": {...}}` message and close code 1008.

Authentication (F14): send `Authorization: Bearer <access token>` on the upgrade request, or, from a browser
that cannot set headers, send `{"token": "<access token>"}` as the first message within 5 seconds. A token is
never accepted in the URL (URLs end up in logs). In local mode loopback clients need no token. Failure: one
`{"error": {...}}` message, close code 1008.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from backend.app.api.deps import Runtime, authenticate_connection, bearer_token
from backend.app.services.jobs import JobService
from common.errors import CADError, ErrorCode, is_retryable_by_default

router = APIRouter(tags=["Jobs"])
PAGE = 500
AUTH_WAIT_SECONDS = 5.0


async def _error(
    websocket: WebSocket, code: ErrorCode, message: str, retryable: bool | None = None
) -> None:
    await websocket.send_json(
        {
            "error": {
                "code": code.value,
                "message": message,
                "retryable": is_retryable_by_default(code)
                if retryable is None
                else retryable,
                "correlation_id": getattr(websocket.state, "correlation_id", None),
            }
        }
    )
    await websocket.close(code=1008)


async def _actor(websocket: WebSocket, runtime: Runtime) -> str | None:
    """The authenticated user id, or ``None`` after the error was sent and the socket closed."""
    token = bearer_token(websocket) or None
    try:
        if token is None and runtime.auth_mode != "local":
            try:
                first = await asyncio.wait_for(
                    websocket.receive_json(), AUTH_WAIT_SECONDS
                )
            except (TimeoutError, ValueError, KeyError):
                first = None
            value = first.get("token") if isinstance(first, dict) else None
            token = value if isinstance(value, str) else ""
        principal = await run_in_threadpool(
            authenticate_connection, runtime, websocket, token
        )
    except CADError as exc:
        await _error(websocket, exc.code, exc.message, bool(exc.retryable))
        return None
    return principal.user_id


@router.websocket("/ws/jobs/{job_id}")
async def stream_job_events(
    websocket: WebSocket, job_id: str, runtime: Runtime, after: int = 0
) -> None:
    await websocket.accept()
    actor = await _actor(websocket, runtime)
    if actor is None:
        return
    jobs = JobService(runtime, actor)
    try:
        await run_in_threadpool(jobs.authorize, job_id)
    except CADError as exc:
        await websocket.send_json(
            {
                "error": {
                    "code": exc.code.value,
                    "message": exc.message,
                    "retryable": bool(exc.retryable),
                    "correlation_id": getattr(websocket.state, "correlation_id", None),
                }
            }
        )
        await websocket.close(code=1008)
        return
    except Exception:  # noqa: BLE001 - never leak details over the socket
        await websocket.send_json(
            {
                "error": {
                    "code": ErrorCode.INTERNAL_ERROR.value,
                    "message": "The stream failed.",
                    "retryable": is_retryable_by_default(ErrorCode.INTERNAL_ERROR),
                    "correlation_id": None,
                }
            }
        )
        await websocket.close(code=1011)
        return
    last = max(after, 0)
    try:
        while True:
            events, finished = await run_in_threadpool(
                jobs.stream_state, job_id, last, PAGE
            )
            for event in events:
                await websocket.send_json(event)
                last = event["sequence"]
            if (
                finished and len(events) < PAGE
            ):  # the status was read before the events: nothing is missing
                break
            await asyncio.sleep(runtime.event_poll_seconds)
    except (WebSocketDisconnect, RuntimeError):
        return
    await websocket.close(code=1000)
