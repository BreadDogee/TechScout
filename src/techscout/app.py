import json
import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4
from argon2 import PasswordHasher
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from pydantic import BaseModel, Field
from techscout.api.auth import token, admin_from_header, password_matches
from techscout.config import Settings, get_settings
from techscout.adapters.demo import demo_candidates
from techscout.adapters.memory import MemoryRepository
from techscout.adapters.openrouter import ProfileInterpreter
from techscout.domain.errors import ClarificationRequired, ProfileNotConfirmed, InterpretationUnavailable, IdempotencyConflict, MissingBudget
from techscout.domain.models import AlternativeResults, Candidate, ImportReport, Profile, Selection
from techscout.services.imports import MAX_BYTES, validate_file
from techscout.services.selection import SelectionService


class TextInput(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900


def create_app(settings: Settings | None = None, repository=None, parser=None) -> FastAPI:
    s = settings or get_settings()
    secret = s.jwt_secret.get_secret_value()
    if s.environment == "production" and (s.backend != "postgres" or len(secret) < 32 or not s.admin_password.get_secret_value()):
        raise ValueError("Production requires PostgreSQL, a JWT secret, and admin credentials")
    admin_hash = PasswordHasher().hash(s.admin_password.get_secret_value()) if s.admin_password.get_secret_value() else ""
    memory = repository if repository is not None else MemoryRepository(demo_candidates())
    log = logging.getLogger("techscout")
    registry = CollectorRegistry()
    count = Counter("techscout_http_requests_total", "HTTP requests", ["method", "route", "status"], registry=registry)
    duration = Histogram("techscout_http_duration_seconds", "Request duration", ["method", "route"], registry=registry)

    def interpreter(cache=None):
        return parser or ProfileInterpreter(
            s.openrouter_key.get_secret_value(), s.openrouter_model, cache,
        )

    @asynccontextmanager
    async def lifespan(app):
        pool = cache = broker = None
        try:
            if s.backend == "postgres" and repository is None:
                import asyncpg
                from techscout.adapters.postgres import PostgresRepository
                pool = await asyncpg.create_pool(s.database_url.get_secret_value(), min_size=1, max_size=10, command_timeout=5)
                app.state.repository = PostgresRepository(pool)
            if s.cache_url.get_secret_value():
                from redis.asyncio import Redis
                cache = Redis.from_url(s.cache_url.get_secret_value(), socket_timeout=1)
            app.state.parser = interpreter(cache)
            if s.async_import:
                if s.backend != "postgres":
                    raise ValueError("Async import requires durable PostgreSQL")
                from techscout.adapters.broker import Broker
                broker = Broker(s.broker_url.get_secret_value())
                app.state.broker = broker
            yield
        finally:
            if broker:
                await broker.close()
            if cache:
                await cache.aclose()
            if pool:
                await pool.close()

    app = FastAPI(title="TechScout API", version=s.version, lifespan=lifespan)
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
        count.labels(req.method, route, str(response.status_code)).inc()
        duration.labels(req.method, route).observe(elapsed)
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

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/profiles/interpretations", response_model=Profile)
    async def interpret(body: TextInput):
        if not body.text.strip():
            raise HTTPException(422, "Опишите задачу")
        try:
            return await app.state.parser.interpret(body.text)
        except (ClarificationRequired, MissingBudget) as e:
            raise HTTPException(422, str(e)) from e
        except InterpretationUnavailable as e:
            raise HTTPException(503, str(e)) from e

    @app.get("/v1/catalog", response_model=list[Candidate])
    async def catalog():
        return [c for c in await app.state.repository.candidates() if c.is_active]

    @app.post("/v1/selections", status_code=201, response_model=Selection, responses={200: {"model": Selection}})
    async def create_selection(body: Profile, response: Response, idempotency_key: str | None = Header(None, max_length=128)):
        try:
            result, created = await SelectionService(app.state.repository).create(body, idempotency_key)
        except ProfileNotConfirmed as e:
            raise HTTPException(422, str(e)) from e
        except IdempotencyConflict as e:
            raise HTTPException(409, str(e)) from e
        response.status_code = 201 if created else 200
        return result

    @app.get("/v1/selections/{selection_id}", response_model=Selection)
    async def get_selection(selection_id: str):
        result = await app.state.repository.selection(selection_id)
        if result is None:
            raise HTTPException(404, "Подборка не найдена")
        return result

    @app.get("/v1/selections/{selection_id}/alternatives", response_model=AlternativeResults)
    async def get_alternatives(selection_id: str):
        repo = app.state.repository
        result = await repo.selection(selection_id)
        if result is None:
            raise HTTPException(404, "Подборка не найдена")
        return AlternativeResults(items=await SelectionService(repo).alternatives(result))

    @app.post("/v1/auth/token", response_model=TokenResponse)
    async def login(body: Login):
        valid = password_matches(admin_hash, body.password)
        if not valid or body.email != s.admin_email:
            raise HTTPException(401, "Неверные данные для входа")
        return TokenResponse(access_token=token(secret, body.email))

    @app.patch("/v1/catalog/{model_id}")
    async def exclude(model_id: str, authorization: str | None = Header(None)):
        admin_from_header(secret, authorization)
        if not await app.state.repository.exclude(model_id):
            raise HTTPException(404, "Модель не найдена")
        return {"id": model_id, "is_active": False}

    @app.post("/v1/imports", status_code=201, response_model=ImportReport, responses={202: {"model": ImportReport}})
    async def upload(response: Response, file: UploadFile = File(...), kind: str = Form("catalog"), authorization: str | None = Header(None)):
        actor = admin_from_header(secret, authorization)
        if kind not in {"catalog", "offers"} or not (file.filename or "").lower().endswith(".csv"):
            raise HTTPException(422, "Требуется CSV и тип catalog/offers")
        data = await file.read(MAX_BYTES + 1)
        try:
            text = validate_file(data)
        except OverflowError as e:
            raise HTTPException(413, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        ident = str(uuid4())
        repo = app.state.repository
        await repo.create_import(ident, kind, text, file.filename or "import.csv", actor)
        if s.async_import:
            # Publication is best effort; the worker's pending scan restores any lost wakeup.
            try:
                await app.state.broker.publish(ident)
            except Exception:
                log.warning("import_wakeup_unavailable")
            response.status_code = 202
            return ImportReport(id=ident, status="uploaded")
        return await repo.process_import(ident)

    @app.get("/v1/imports/{import_id}", response_model=ImportReport)
    async def report(import_id: str, authorization: str | None = Header(None)):
        admin_from_header(secret, authorization)
        result = await app.state.repository.report(import_id)
        if result is None:
            raise HTTPException(404, "Загрузка не найдена")
        return result

    return app
