import asyncio
from contextlib import asynccontextmanager

from argon2 import PasswordHasher
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from techscout.adapters.demo import demo_candidates
from techscout.adapters.memory import MemoryRepository
from techscout.adapters.openrouter import ProfileInterpreter
from techscout.adapters.parserdata import ParserData
from techscout.adapters.support_registry import SupportRegistry
from techscout.adapters.web_search import WebSearch
from techscout.api.middleware import problem, request_context
from techscout.api.limits import BodyLimit
from techscout.api.observability import Metrics, check_dependencies
from techscout.api.v1 import router as v1_router
from techscout.config import Settings, get_settings
from techscout.logging import configure_logging
from techscout.services.catalog_research import CatalogResearch
from techscout.services.live_check import LiveCheck


def create_app(settings: Settings | None = None, repository=None, parser=None) -> FastAPI:
    s = settings or get_settings()
    secret = s.jwt_secret.get_secret_value()
    if s.environment == "production" and (s.backend != "postgres" or len(secret) < 32 or not s.admin_password.get_secret_value()):
        raise ValueError("Production requires PostgreSQL, a JWT secret, and admin credentials")
    admin_hash = PasswordHasher().hash(s.admin_password.get_secret_value()) if s.admin_password.get_secret_value() else ""
    memory = repository if repository is not None else MemoryRepository(demo_candidates())
    configure_logging(s.log_level)

    def interpreter(cache=None):
        return parser or ProfileInterpreter(
            s.openrouter_key.get_secret_value(), s.openrouter_model, cache,
            ollama_url=s.ollama_url, ollama_model=s.ollama_model,
        )

    @asynccontextmanager
    async def lifespan(app):
        pool = cache = broker = price_refresh = None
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
            app.state.pool = pool
            app.state.cache = cache
            app.state.live_check = make_live_check(app.state.repository)
            if app.state.live_check and pool:
                price_refresh = asyncio.create_task(app.state.live_check.refresh_prices_periodically())
            yield
        finally:
            if price_refresh:
                price_refresh.cancel()
                await asyncio.gather(price_refresh, return_exceptions=True)
            if broker:
                await broker.close()
            if cache:
                await cache.aclose()
            if pool:
                await pool.close()

    app = FastAPI(title="TechScout API", version=s.version, lifespan=lifespan,
                  openapi_url=None if s.environment == "production" else "/openapi.json")
    app.state.settings = s
    app.state.admin_hash = admin_hash
    app.state.metrics = Metrics(s.version)
    app.state.cache = app.state.broker = app.state.pool = None
    app.state.repository = memory
    app.state.parser = interpreter()

    web = WebSearch(s.ollama_web_key.get_secret_value(), browser_url=s.browser_search_url,
                    gemini_key=s.gemini_search_key.get_secret_value(), gemini_model=s.gemini_search_model,
                    brave_key=s.brave_search_key.get_secret_value(), tavily_key=s.tavily_search_key.get_secret_value())
    support_registry = SupportRegistry()
    parserdata_token = s.parserdata_token.get_secret_value()
    app.state.catalog_research = CatalogResearch(s.ollama_url, s.ollama_model, s.ollama_web_key.get_secret_value(),
                               web=web, support=support_registry,
                               parserdata=ParserData(parserdata_token) if parserdata_token else None)
    web_enabled = (
        s.browser_search_url or s.ollama_web_key.get_secret_value() or s.gemini_search_key.get_secret_value()
        or s.brave_search_key.get_secret_value() or s.tavily_search_key.get_secret_value()
    )

    def make_live_check(repo):
        if web_enabled:
            return LiveCheck(web, s.ollama_url, s.ollama_model, support=support_registry, repository=repo)

    app.state.live_check = make_live_check(memory)
    app.state.research_lock = asyncio.Lock()

    @app.exception_handler(HTTPException)
    async def handle_http(req, exc):
        result = problem(req, exc.status_code, str(exc.detail))
        result.headers.update(exc.headers or {})
        return result

    @app.exception_handler(RequestValidationError)
    async def handle_validation(req, exc):
        return problem(req, 422, "Проверьте поля", [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()])

    app.add_middleware(BodyLimit)
    app.middleware("http")(request_context)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/version")
    async def version():
        return {"version": s.version, "environment": s.environment}

    @app.get("/ready")
    async def ready(response: Response):
        details = await check_dependencies(app.state)
        if details["status"] == "unavailable":
            response.status_code = 503
        return details

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        await app.state.metrics.refresh(app.state)
        return Response(generate_latest(app.state.metrics.registry), media_type=CONTENT_TYPE_LATEST)

    app.include_router(v1_router)
    return app
