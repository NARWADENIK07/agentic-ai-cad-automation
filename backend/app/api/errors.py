"""C11 error envelope and the handlers that produce it (F12).

``{"error": {"code", "message", "correlation_id", "retryable"}}``. Messages are safe text:
no stack traces, no filesystem paths, no input values. The envelope applies to ``/api/v1``;
legacy routes keep their original ``{"detail": ...}`` bodies.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from common.errors import CADError, ErrorCode, http_status, is_retryable_by_default

API_PREFIX = "/api/v1"
log = logging.getLogger("backend.api")

HTTP_TO_CODE = {
    400: ErrorCode.INVALID_OPERATION,
    401: ErrorCode.AUTHENTICATION_REQUIRED,
    403: ErrorCode.PERMISSION_DENIED,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.INVALID_OPERATION,
    409: ErrorCode.CONFLICT,
    429: ErrorCode.RATE_LIMITED,
}


def correlation_id_of(request: Request) -> str | None:
    return getattr(request.state, "correlation_id", None)


def envelope(
    code: ErrorCode,
    message: str,
    request: Request,
    *,
    retryable: bool | None = None,
    status: int | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": code.value,
            "message": message,
            "correlation_id": correlation_id_of(request),
            "retryable": is_retryable_by_default(code)
            if retryable is None
            else retryable,
        }
    }
    return JSONResponse(body, status_code=status or http_status(code))


def _is_v1(request: Request) -> bool:
    return request.url.path == API_PREFIX or request.url.path.startswith(
        API_PREFIX + "/"
    )


def validation_message(exc: RequestValidationError) -> str:
    """Field names and rules only; never the submitted values."""
    parts = [
        f"{'.'.join(str(p) for p in e['loc'] if p != 'body')}: {e['msg']}"
        for e in exc.errors()[:5]
    ]
    return "The request is not valid. " + "; ".join(parts)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CADError)
    async def _cad_error(request: Request, exc: CADError) -> JSONResponse:
        return envelope(exc.code, exc.message, request, retryable=exc.retryable)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):  # noqa: ANN202
        if not _is_v1(request):
            return await request_validation_exception_handler(request, exc)
        return envelope(ErrorCode.INVALID_PARAMETERS, validation_message(exc), request)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):  # noqa: ANN202
        if not _is_v1(request):
            return await http_exception_handler(request, exc)
        code = HTTP_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        message = {
            404: "The resource does not exist.",
            405: "This method is not allowed here.",
        }.get(exc.status_code, "The request failed.")
        return envelope(code, message, request, status=exc.status_code)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):  # noqa: ANN202
        log.exception(
            "unhandled error", extra={"path": request.url.path}
        )  # trace goes to protected logs only
        if not _is_v1(request):
            return PlainTextResponse("Internal Server Error", status_code=500)
        return envelope(
            ErrorCode.INTERNAL_ERROR, "An internal error occurred.", request
        )
