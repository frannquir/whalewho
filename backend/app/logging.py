"""structlog configuration and request-scoped context.

Every log line emitted while handling a request carries ``request_id`` so a
provider fallthrough can be traced back to the caller that triggered it.
"""

from __future__ import annotations

import logging
import sys
import uuid
from contextvars import ContextVar

import structlog

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)


def new_request_id() -> str:
    return uuid.uuid4().hex[:16]


def _inject_request_id(
    _logger: structlog.types.WrappedLogger,
    _name: str,
    event_dict: structlog.types.EventDict,
) -> structlog.types.EventDict:
    request_id = request_id_ctx.get()
    if request_id is not None:
        event_dict.setdefault("request_id", request_id)
    return event_dict


def configure_logging(*, level: str = "INFO", json_output: bool = False) -> None:
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, level.upper(), logging.INFO),
        force=True,
    )
    # uvicorn's access log duplicates our request middleware.
    logging.getLogger("uvicorn.access").disabled = True

    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=False)
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            _inject_request_id,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper(), logging.INFO)
        ),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    # `structlog.stdlib.get_logger` is the typed alias of `structlog.get_logger`
    # — same lazy proxy at runtime, but declared to return a BoundLogger instead
    # of Any, so a misspelled call on a logger is caught here rather than lost.
    return structlog.stdlib.get_logger(name)
