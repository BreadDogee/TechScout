import json
import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from argon2 import PasswordHasher
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from techscout.adapters.demo import demo_candidates
from techscout.adapters.memory import MemoryRepository
from techscout.adapters.openrouter import ProfileInterpreter
from techscout.api.v1 import router as v1_router
from techscout.config import Settings, get_settings


def create_app(settings: Settings | None = None, repository=None, parser=None) -> FastAPI:
    s = settings or get_settings()
    secret = s.jwt_secret.get_secret_value()
    if s.environment == "production" and (s.backend != "postgres" or len(secret) < 32 or not s.admin_password.get_secret_value()):
        raise ValueError("Production requires PostgreSQL, a JWT secret, and admin credentials")
    admin_hash = PasswordHasher().hash(s.admin_password.get_secret_value()) if s.admin_password.get_secret_value() else ""
    memory = repository if repository is not None else MemoryRepository(demo_candidates())
    log = logging.getLogger("techscout")

    def interpreter(cache=None):
        return parser or ProfileInterpreter(
            s.openrouter_key.get_secret_value(), s.openrouter_model, cache,
        )

    @asynccontextmanager
    async def lifespan(app):
        pool = None
        try:
            if s.backend == "postgres" and repository is None:
                import asyncpg
                from techscout.adapters.postgres import PostgresRepository
                pool = await asyncpg.create_pool(s.database_url.get_secret_value(), min_size=1, max_size=10, command_timeout=5)
                app.state.repository = PostgresRepository(pool)
            yield
        finally:
            if pool:
                await pool.close()

    app = FastAPI(title="TechScout API", version=s.version, lifespan=lifespan)
    app.state.settings = s
    app.state.admin_hash = admin_hash
    app.state.repository = memory
    app.state.parser = interpreter()

    def problem(req, status, message, errors=None):
        data = {"type": f"urn:techscout:problem:{status}", "title": message, "status": status,
                "request_id": getattr(req.state, "request_id", "unknown")}
        if errors is not None:
            data["errors"] = errors
        return JSONResponse(data, status_code=status, media_type="application/problem+json")

    @app.exception_handler(HTTPException)
    async def handle_http(req, exc):
        return problem(req, exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def handle_validation(req, exc):
        return problem(req, 422, "Проверьте поля", [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()])

    @app.middleware("http")
    async def context(req: Request, call_next):
        req.state.request_id = str(uuid4())
        start = time.perf_counter()
        try:
            response = await call_next(req)
        except Exception:
            # Deliberately omit exception messages (may contain user input or secrets).
            response = problem(req, 500, "Внутренняя ошибка")
        route = getattr(req.scope.get("route"), "path", "unmatched")
        elapsed = time.perf_counter() - start
        response.headers["X-Request-Id"] = req.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        log.info(json.dumps({"event": "request_handled", "timestamp": time.time(), "level": "info",
                             "request_id": req.state.request_id, "route": route, "status": response.status_code,
                             "duration_ms": round(elapsed * 1000, 2)}))
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/version")
    async def version():
        return {"version": s.version, "environment": s.environment}

    @app.get("/ready")
    async def ready():
        try:
            if await app.state.repository.ready():
                return {"status": "ok", "backend": s.backend}
        except Exception:
            pass
        raise HTTPException(503, "Хранилище недоступно")

    app.include_router(v1_router)
    return app
