import re
from collections.abc import Awaitable, Callable
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import Request, Response
from fastapi.responses import JSONResponse

REQUEST_ID_HEADER = "X-Request-Id"
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


def problem(request: Request, status: int, message: str, errors=None) -> JSONResponse:
    data = {
        "type": f"urn:techscout:problem:{status}",
        "title": message,
        "status": status,
        "request_id": getattr(request.state, "request_id", "unknown"),
    }
    if errors is not None:
        data["errors"] = errors
    return JSONResponse(data, status_code=status, media_type="application/problem+json")


async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    incoming_id = request.headers.get(REQUEST_ID_HEADER, "")
    request_id = incoming_id if VALID_REQUEST_ID.fullmatch(incoming_id) else str(uuid4())
    request.state.request_id = request_id
    state = request.app.state
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id, method=request.method)
    logger = structlog.get_logger()
    start = perf_counter()
    error_type = None
    try:
        try:
            response = await call_next(request)
        except Exception as exc:
            # Exception messages can contain request data or secrets.
            error_type = type(exc).__name__
            response = problem(request, 500, "Внутренняя ошибка")

        route = getattr(request.scope.get("route"), "path", "unmatched")
        elapsed = perf_counter() - start
        state.request_count.labels(request.method, route, str(response.status_code)).inc()
        state.request_duration.labels(request.method, route).observe(elapsed)
        response.headers[REQUEST_ID_HEADER] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        fields = {"route": route, "status": response.status_code, "duration_ms": round(elapsed * 1000, 2)}
        if error_type is None:
            logger.info("request_handled", **fields)
        else:
            logger.error("request_failed", error_type=error_type, **fields)
        return response
    finally:
        structlog.contextvars.clear_contextvars()
