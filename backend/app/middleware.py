"""Request-scoped logging context.

Assigns every request an id, binds it for structlog, echoes it back as
``X-Request-ID``, and logs one line per request with its outcome. An inbound
``X-Request-ID`` is honoured so a trace can span the frontend and this service.
"""

from __future__ import annotations

import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.logging import get_logger, new_request_id, request_id_ctx

logger = get_logger("app.request")

REQUEST_ID_HEADER = "X-Request-ID"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER)
        # Cap the length so a hostile header cannot bloat every log line.
        request_id = (incoming or new_request_id())[:64]
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            # The exception handlers build the response; this only records timing,
            # then re-raises so Starlette's handling still runs.
            logger.exception(
                "request.failed",
                method=request.method,
                path=request.url.path,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            request_id_ctx.reset(token)
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers[REQUEST_ID_HEADER] = request_id
        # Surfaces backend latency to the browser without a separate trace tool.
        response.headers["Server-Timing"] = f"app;dur={duration_ms}"

        log = logger.info if response.status_code < 500 else logger.error
        log(
            "request.completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
        request_id_ctx.reset(token)
        return response
