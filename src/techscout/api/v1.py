import re
from asyncio import Lock
from typing import Annotated
from uuid import uuid4

import structlog
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from techscout.adapters.broker import Broker
from techscout.adapters.openrouter import ProfileInterpreter
from techscout.api.auth import admin_from_header, password_matches, token
from techscout.api.limits import throttle
from techscout.api.dependencies import (
    get_admin_hash,
    get_api_settings,
    get_catalog_research,
    get_import_broker,
    get_parser,
    get_repository,
    get_research_lock,
    get_selection_service,
)
from techscout.config import Settings
from techscout.domain.errors import (
    ClarificationRequired,
    IdempotencyConflict,
    InterpretationUnavailable,
    MissingBudget,
    ProfileNotConfirmed,
)
from techscout.domain.models import AlternativeResults, Candidate, ImportReport, Profile, Selection
from techscout.ports.repository import Repository
from techscout.services.catalog_research import CatalogResearch, ResearchFailed
from techscout.services.imports import MAX_BYTES, validate_file
from techscout.services.live_check import model_detail_question, model_only, named_models, price_question
from techscout.services.selection import SelectionService

router = APIRouter(prefix="/v1")


class TextInput(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=1000)
    default_unlimited: bool = False


class Login(BaseModel, extra="forbid"):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900


class ResearchRequest(BaseModel, extra="forbid"):
    name: str = Field(min_length=3, max_length=100, pattern=r"^[\w .+()\-]+$")


class ResearchResult(BaseModel):
    report: ImportReport
    sources: list[str]
    priced_configurations: int = Field(ge=0)


@router.post("/profiles/interpretations", response_model=Profile)
async def interpret(
    body: TextInput,
    repo: Annotated[Repository, Depends(get_repository)],
    parser: Annotated[ProfileInterpreter, Depends(get_parser)],
):
    if not body.text.strip():
        raise HTTPException(422, "Опишите задачу")
    try:
        if body.default_unlimited:
            names = named_models(body.text, await repo.candidates())
            if model_only(body.text, names):
                return Profile(budget_rub=None, requested_models=names, live_check=True)
            if names and price_question(body.text) and not re.search(
                r"\b(?:до|без|не|и|или|сравни|если|какие|какой)\b|\bкакая\b(?!\s+цена\b)|"
                r"[,;:]|\d\s*(?:гб|тб|%)|\d\s*[/+]", body.text.casefold()
            ):
                return Profile(budget_rub=None, requested_models=names, live_check=True)
            try:
                profile = await parser.interpret(body.text, default_unlimited=True)
            except ClarificationRequired:
                if len(names) != 1 or not model_detail_question(body.text):
                    raise
                profile = Profile(budget_rub=None, unverified_requests=(body.text.strip()[:120],))
            return profile.model_copy(update={"requested_models": names, "live_check": True})
        return await parser.interpret(body.text)
    except (ClarificationRequired, MissingBudget) as e:
        raise HTTPException(422, str(e)) from e
    except InterpretationUnavailable as e:
        raise HTTPException(503, str(e)) from e


@router.get("/catalog", response_model=list[Candidate])
async def catalog(repo: Annotated[Repository, Depends(get_repository)]):
    return [c for c in await repo.candidates() if c.is_active]


@router.post("/catalog/research", response_model=ResearchResult)
async def research_model(
    request: Request,
    response: Response,
    body: ResearchRequest,
    settings: Annotated[Settings, Depends(get_api_settings)],
    repo: Annotated[Repository, Depends(get_repository)],
    research: Annotated[CatalogResearch, Depends(get_catalog_research)],
    research_lock: Annotated[Lock, Depends(get_research_lock)],
    authorization: str | None = Header(None),
):
    actor = admin_from_header(settings.jwt_secret.get_secret_value(), authorization)
    await throttle(request, response, "research", 6, actor)
    name = " ".join(body.name.split())
    if sum(character.isalnum() for character in name) < 3:
        raise HTTPException(422, "Введите название модели")
    if research_lock.locked():
        raise HTTPException(429, "Уже проверяется другая модель. Повторите после завершения.")
    async with research_lock:
        try:
            existing = await repo.candidates()
            checks = await repo.price_checks()
            known_listings = tuple(dict.fromkeys(item for row in existing
                if row.is_active and row.name.casefold() == name.casefold()
                for item in checks.get(row.offer_id, ((), None))[0]))
            content, sources, price_sources = await research.collect(
                name, existing, known_listings,
            )
        except ResearchFailed as exc:
            raise HTTPException(422, str(exc)) from exc
        ident = str(uuid4())
        await repo.create_import(ident, "catalog", content, "web-research.csv", actor)
        report = await repo.process_import(ident)
        if not report.accepted_count:
            raise HTTPException(422, "Ни одна конфигурация не прошла проверку каталога.")
        await repo.remember_price_sources(price_sources)
        return ResearchResult(report=report, sources=sources, priced_configurations=len(price_sources))


@router.post("/selections", status_code=201, response_model=Selection, responses={200: {"model": Selection}})
async def create_selection(
    request: Request,
    body: Profile,
    response: Response,
    service: Annotated[SelectionService, Depends(get_selection_service)],
    idempotency_key: str | None = Header(None, max_length=128),
):
    try:
        result, created = await service.create(body, idempotency_key)
    except ProfileNotConfirmed as e:
        raise HTTPException(422, str(e)) from e
    except IdempotencyConflict as e:
        raise HTTPException(409, str(e)) from e
    response.status_code = 201 if created else 200
    if created:
        request.app.state.metrics.selections.labels(result.status).inc()
    return result


@router.get("/selections/{selection_id}", response_model=Selection)
async def get_selection(selection_id: str, repo: Annotated[Repository, Depends(get_repository)]):
    result = await repo.selection(selection_id)
    if result is None:
        raise HTTPException(404, "Подборка не найдена")
    return result


@router.get("/selections/{selection_id}/alternatives", response_model=AlternativeResults)
async def get_alternatives(selection_id: str, repo: Annotated[Repository, Depends(get_repository)]):
    result = await repo.selection(selection_id)
    if result is None:
        raise HTTPException(404, "Подборка не найдена")
    return AlternativeResults(items=await SelectionService(repo).alternatives(result))


@router.post("/auth/token", response_model=TokenResponse)
async def login(
    request: Request,
    response: Response,
    body: Login,
    settings: Annotated[Settings, Depends(get_api_settings)],
    admin_hash: Annotated[str, Depends(get_admin_hash)],
):
    await throttle(request, response, "login", 10)
    valid = password_matches(admin_hash, body.password)
    if not valid or body.email != settings.admin_email:
        raise HTTPException(401, "Неверные данные для входа")
    return TokenResponse(access_token=token(settings.jwt_secret.get_secret_value(), body.email))


@router.patch("/catalog/{model_id}")
async def exclude(
    model_id: str,
    settings: Annotated[Settings, Depends(get_api_settings)],
    repo: Annotated[Repository, Depends(get_repository)],
    authorization: str | None = Header(None),
):
    actor = admin_from_header(settings.jwt_secret.get_secret_value(), authorization)
    if not await repo.exclude(model_id, actor=actor):
        raise HTTPException(404, "Модель не найдена")
    return {"id": model_id, "is_active": False}


@router.post("/imports", status_code=201, response_model=ImportReport, responses={202: {"model": ImportReport}})
async def upload(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_api_settings)],
    repo: Annotated[Repository, Depends(get_repository)],
    broker: Annotated[Broker | None, Depends(get_import_broker)],
    file: UploadFile = File(...),
    kind: str = Form("catalog"),
    authorization: str | None = Header(None),
):
    actor = admin_from_header(settings.jwt_secret.get_secret_value(), authorization)
    await throttle(request, response, "import", 20, actor)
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
    await repo.create_import(ident, kind, text, file.filename or "import.csv", actor)
    if settings.async_import:
        # Publication is best effort; the worker's pending scan restores any lost wakeup.
        if broker is None:
            structlog.get_logger().warning("import_wakeup_unavailable")
        else:
            try:
                await broker.publish(ident)
            except Exception:
                structlog.get_logger().warning("import_wakeup_unavailable")
        response.status_code = 202
        return ImportReport(id=ident, status="uploaded")
    return await repo.process_import(ident)


@router.get("/imports/{import_id}", response_model=ImportReport)
async def report(
    import_id: str,
    settings: Annotated[Settings, Depends(get_api_settings)],
    repo: Annotated[Repository, Depends(get_repository)],
    authorization: str | None = Header(None),
):
    admin_from_header(settings.jwt_secret.get_secret_value(), authorization)
    result = await repo.report(import_id)
    if result is None:
        raise HTTPException(404, "Загрузка не найдена")
    return result
