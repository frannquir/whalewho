"""RFC 7807 problem+json error handling.

One error shape for every failure, so the frontend has a single branch to write.
Handlers are registered in :func:`install_error_handlers`.

Every problem response carries the ``request_id`` that structlog also stamped on
the server-side logs, which makes a screenshot of a failed request directly
greppable against the log stream.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.cursor import CursorError
from app.domain.validators import InvalidAddressError
from app.logging import get_logger, request_id_ctx
from app.providers.base import ProviderError

logger = get_logger(__name__)

CONTENT_TYPE = "application/problem+json"

# Stable, documentable type URIs. Clients should branch on these, not on prose.
PROBLEM_BASE = "https://api.solana-analytics.dev/problems"

TYPE_VALIDATION = f"{PROBLEM_BASE}/validation-error"
TYPE_NOT_FOUND = f"{PROBLEM_BASE}/not-found"
TYPE_INVALID_CURSOR = f"{PROBLEM_BASE}/invalid-cursor"
TYPE_INVALID_ADDRESS = f"{PROBLEM_BASE}/invalid-address"
TYPE_UPSTREAM = f"{PROBLEM_BASE}/upstream-unavailable"
TYPE_INTERNAL = f"{PROBLEM_BASE}/internal-error"


class ProblemDetail(BaseModel):
    """An RFC 7807 problem document."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "type": f"{PROBLEM_BASE}/validation-error",
                    "title": "Request validation failed",
                    "status": 422,
                    "detail": "address must decode to 32 bytes, got 20",
                    "instance": "/api/v1/wallets/notavalidaddress",
                    "request_id": "9f2c1ab34de5f607",
                    "errors": [
                        {
                            "loc": ["path", "address"],
                            "msg": "address must decode to 32 bytes, got 20",
                            "type": "value_error",
                        }
                    ],
                }
            ]
        }
    )

    type: str = Field(description="Stable URI identifying the problem class.")
    title: str = Field(description="Short, human-readable summary.")
    status: int = Field(description="HTTP status code, repeated for convenience.")
    detail: str | None = Field(default=None, description="Explanation for this occurrence.")
    instance: str | None = Field(default=None, description="Path that produced the problem.")
    request_id: str | None = Field(
        default=None, description="Correlates with the `X-Request-ID` header and server logs."
    )
    errors: list[dict[str, Any]] | None = Field(
        default=None, description="Field-level detail, for validation failures."
    )


def problem_response(
    request: Request,
    *,
    status_code: int,
    title: str,
    problem_type: str,
    detail: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    problem = ProblemDetail(
        type=problem_type,
        title=title,
        status=status_code,
        detail=detail,
        instance=request.url.path,
        request_id=request_id_ctx.get(),
        errors=errors,
    )
    return JSONResponse(
        status_code=status_code,
        content=problem.model_dump(mode="json", exclude_none=True),
        media_type=CONTENT_TYPE,
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "loc": [str(part) for part in error.get("loc", ())],
                "msg": error.get("msg", ""),
                "type": error.get("type", ""),
            }
            for error in exc.errors()
        ]
        first = errors[0]["msg"] if errors else "Invalid request"
        return problem_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Request validation failed",
            problem_type=TYPE_VALIDATION,
            detail=first,
            errors=errors,
        )

    @app.exception_handler(InvalidAddressError)
    async def _bad_address(request: Request, exc: InvalidAddressError) -> JSONResponse:
        return problem_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Invalid Solana address",
            problem_type=TYPE_INVALID_ADDRESS,
            detail=str(exc),
        )

    @app.exception_handler(CursorError)
    async def _bad_cursor(request: Request, exc: CursorError) -> JSONResponse:
        return problem_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Invalid pagination cursor",
            problem_type=TYPE_INVALID_CURSOR,
            detail=(
                f"{exc}. Cursors are opaque — pass back `page_info.next_cursor` "
                "verbatim rather than constructing one."
            ),
        )

    @app.exception_handler(ValueError)
    async def _value_error(request: Request, exc: ValueError) -> JSONResponse:
        # Services raise plain ValueError for client-supplied garbage that got past
        # schema validation (a cursor that decodes but is nonsense, for instance).
        return problem_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Invalid request parameter",
            problem_type=TYPE_VALIDATION,
            detail=str(exc),
        )

    @app.exception_handler(ProviderError)
    async def _provider_error(request: Request, exc: ProviderError) -> JSONResponse:
        # Reaching here means even the fixture fallback failed, which is a
        # packaging problem rather than an upstream one — hence 503 with detail.
        logger.error("provider.unhandled", reason=exc.reason, provider=exc.provider)
        return problem_response(
            request,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            title="Upstream data unavailable",
            problem_type=TYPE_UPSTREAM,
            detail=exc.reason,
            headers={"Retry-After": "30"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        titles = {
            404: "Resource not found",
            405: "Method not allowed",
            409: "Conflict",
            429: "Too many requests",
        }
        problem_types = {404: TYPE_NOT_FOUND}
        default_type = f"{PROBLEM_BASE}/http-{exc.status_code}"
        return problem_response(
            request,
            status_code=exc.status_code,
            title=titles.get(exc.status_code, "Request failed"),
            problem_type=problem_types.get(exc.status_code, default_type),
            detail=str(exc.detail) if exc.detail else None,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Log the traceback, return an opaque message: internals must not leak.
        logger.exception("request.unhandled_exception", error=str(exc))
        return problem_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            title="Internal server error",
            problem_type=TYPE_INTERNAL,
            detail="An unexpected error occurred. Quote the request_id when reporting it.",
        )
