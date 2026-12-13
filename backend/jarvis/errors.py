"""Stable API error codes and envelope, per docs/api/v1.md.

Legacy (unversioned) routes keep FastAPI's default error bodies so existing clients do not
silently change shape; the envelope applies to /api/v1 only.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .providers.base import ProviderError

V1_PREFIX = "/api/v1"

ERROR_CODES = frozenset(
    {
        "invalid_request",
        "unauthorized",
        "not_found",
        "provider_unavailable",
        "capability_unsupported",
        "capability_unknown",
        "rate_limited",
        "approval_required",
        "permission_denied",
        "cancelled",
        "timed_out",
        "internal_error",
    }
)

_STATUS_TO_CODE = {
    400: "invalid_request",
    401: "unauthorized",
    403: "permission_denied",
    404: "not_found",
    405: "invalid_request",
    409: "invalid_request",
    413: "invalid_request",
    422: "invalid_request",
    429: "rate_limited",
    502: "provider_unavailable",
    503: "provider_unavailable",
    504: "timed_out",
}


class ApiError(Exception):
    """An error whose code and message are safe to return to a client."""

    def __init__(self, code: str, message: str, status_code: int = 400, retryable: bool = False) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


def code_for_status(status_code: int) -> str:
    return _STATUS_TO_CODE.get(status_code, "internal_error" if status_code >= 500 else "invalid_request")


def correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", "unavailable")


def envelope(request: Request, code: str, message: str, retryable: bool = False) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "retryable": retryable,
            "correlation_id": correlation_id(request),
        }
    }


def is_v1(request: Request) -> bool:
    return request.url.path.startswith(V1_PREFIX)

async def api_error_handler(request: Request, exc: ApiError) -> Response:
    if not is_v1(request):
        # Legacy routes keep FastAPI's `{"detail": ...}` shape; only the text is sanitized.
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    return JSONResponse(
        status_code=exc.status_code,
        content=envelope(request, exc.code, exc.message, exc.retryable),
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> Response:
    if not is_v1(request):
        return await request_validation_exception_handler(request, exc)
    errors = exc.errors()
    first = errors[0] if errors else {}
    location = ".".join(str(part) for part in first.get("loc", ())[1:]) or "body"
    message = first.get("msg", "invalid")
    return JSONResponse(
        status_code=422,
        content=envelope(request, "invalid_request", f"{location}: {message}"),
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> Response:
    if not is_v1(request):
        return await http_exception_handler(request, exc)
    detail = exc.detail if isinstance(exc.detail, str) else "request failed"
    return JSONResponse(
        status_code=exc.status_code,
        content=envelope(request, code_for_status(exc.status_code), detail),
        headers=getattr(exc, "headers", None),
    )



_PROVIDER_FAILURE_CODES = frozenset(
    {"provider_unavailable", "timed_out", "rate_limited", "cancelled", "capability_unsupported"}
)


def provider_failure_message(provider_id: str, exc: ProviderError) -> str:
    """Client-safe failure text built only from structured fields.

    Adapter free text and an unrecognized code are deliberately discarded so an adapter that
    violates its own contract cannot leak anything through the legacy `/chat` detail.
    """
    code = exc.code if exc.code in _PROVIDER_FAILURE_CODES else "provider_unavailable"
    message = f"{provider_id}: provider request failed ({code})"
    if exc.upstream_status is not None:
        message += f", upstream status {exc.upstream_status}"
    return message
