import re
from collections.abc import Awaitable, Callable
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import Request, Response
from structlog.contextvars import bind_contextvars, clear_contextvars

REQUEST_ID_HEADER = "X-Request-Id"
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    incoming_id = request.headers.get(REQUEST_ID_HEADER, "")
    request_id = incoming_id if VALID_REQUEST_ID.fullmatch(incoming_id) else str(uuid4())
    request.state.request_id = request_id
    clear_contextvars()
    bind_contextvars(request_id=request_id, method=request.method)

    logger = structlog.get_logger()
    started = perf_counter()
    try:
        response = await call_next(request)
    except Exception as error:
        logger.error(
            "request_failed",
            route=getattr(request.scope.get("route"), "path", "unmatched"),
            status_code=500,
            duration_ms=round((perf_counter() - started) * 1000, 2),
            error_type=type(error).__name__,
        )
        raise
    else:
        logger.info(
            "request_handled",
            route=getattr(request.scope.get("route"), "path", "unmatched"),
            status_code=response.status_code,
            duration_ms=round((perf_counter() - started) * 1000, 2),
        )
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
    finally:
        clear_contextvars()
