import json
import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, File, Form, Request, UploadFile
from pydantic import BaseModel, Field

from techscout.config import Settings, get_settings

logger = logging.getLogger("techscout")


class TextInput(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ProfileInput(BaseModel):
    budget_rub: int | None = Field(default=None, gt=0)
    confirmed: bool = False


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="TechScout API", version=settings.version)

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        request_id = str(uuid4())
        started = perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        logger.info(json.dumps({
            "event": "request_handled",
            "request_id": request_id,
            "method": request.method,
            "route": getattr(request.scope.get("route"), "path", "unmatched"),
            "status": response.status_code,
            "duration_ms": round((perf_counter() - started) * 1000, 2),
        }))
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/version")
    async def version():
        return {"version": settings.version, "environment": settings.environment}

    @app.get("/v1/catalog")
    async def catalog():
        return []

    @app.post("/v1/profiles/interpretations")
    async def interpret(body: TextInput):
        return {"budget_rub": None, "confirmed": False}

    @app.post("/v1/selections")
    async def create_selection(body: ProfileInput):
        return {"id": None, "status": "empty", "items": [], "relax_hint": None}

    @app.get("/v1/selections/{selection_id}")
    async def get_selection(selection_id: str):
        return {"id": selection_id, "status": "empty", "items": [], "relax_hint": None}

    @app.post("/v1/imports")
    async def upload(file: UploadFile = File(...), kind: str = Form("catalog")):
        return {"id": None, "status": "uploaded", "accepted_count": 0, "rejected_count": 0}

    @app.get("/v1/imports/{import_id}")
    async def report(import_id: str):
        return {"id": import_id, "status": "uploaded", "accepted_count": 0, "rejected_count": 0}

    return app
