"""Reject oversized bodies before parsing forms, even without Content-Length."""

from fastapi import HTTPException, Request, Response

from techscout.api.middleware import problem

MAX_REQUEST = 3 * 1024 * 1024  # 2 MiB CSV plus multipart headers


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or len(length) > 12 or int(length) > MAX_REQUEST):
            return await problem(request, 413, "Слишком большой запрос")(scope, receive, send)

        remaining = MAX_REQUEST

        async def bounded_receive():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Слишком большой запрос")
            return message

        await self.app(scope, bounded_receive, send)


async def throttle(request: Request, response: Response, operation: str, limit: int, actor=None):
    # PostgreSQL is shared by API replicas. The memory adapter is for isolated demos.
    pool = request.app.state.pool
    if pool is None:
        return
    from techscout.adapters.postgres import consume_quota

    source = actor or (request.client.host if request.client else "unknown")
    count, retry = await consume_quota(pool, operation, source)
    headers = {"RateLimit-Limit": str(limit), "RateLimit-Remaining": str(max(0, limit - count)),
               "RateLimit-Reset": str(retry)}
    if count > limit:
        raise HTTPException(429, "Слишком много запросов", headers={**headers, "Retry-After": str(retry)})
    response.headers.update(headers)
