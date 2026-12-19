import re
from uuid import uuid4

import structlog
from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from techscout.api.auth import admin_from_header, password_matches, token
from techscout.domain.errors import (
    ClarificationRequired,
    IdempotencyConflict,
    InterpretationUnavailable,
    MissingBudget,
    ProfileNotConfirmed,
)
from techscout.domain.models import AlternativeResults, Candidate, ImportReport, Profile, Selection
from techscout.services.catalog_research import ResearchFailed
from techscout.services.imports import MAX_BYTES, validate_file
from techscout.services.live_check import model_detail_question, model_only, named_models, price_question
from techscout.services.selection import SelectionService

router = APIRouter(prefix="/v1")


class TextInput(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    default_unlimited: bool = False


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900


class ResearchRequest(BaseModel):
    name: str = Field(min_length=3, max_length=100, pattern=r"^[\w .+()\-]+$")

class ResearchResult(BaseModel):
    report: ImportReport
    sources: list[str]
    priced_configurations: int = Field(ge=0)


@router.post("/profiles/interpretations", response_model=Profile)
async def interpret(request: Request, body: TextInput):
    if not body.text.strip():
        raise HTTPException(422, "Опишите задачу")
    try:
        if body.default_unlimited:
            names = named_models(body.text, await request.app.state.repository.candidates())
            if model_only(body.text, names):
                return Profile(budget_rub=None, requested_models=names, live_check=True)
            if names and price_question(body.text) and not re.search(
                r"\b(?:до|без|не|и|или|сравни|если|какие|какой)\b|\bкакая\b(?!\s+цена\b)|"
                r"[,;:]|\d\s*(?:гб|тб|%)|\d\s*[/+]", body.text.casefold()
            ):
                return Profile(budget_rub=None, requested_models=names, live_check=True)
            try:
                profile = await request.app.state.parser.interpret(body.text, default_unlimited=True)
            except ClarificationRequired:
                if len(names) != 1 or not model_detail_question(body.text):
                    raise
                profile = Profile(budget_rub=None, unverified_requests=(body.text.strip()[:120],))
            return profile.model_copy(update={"requested_models": names, "live_check": True})
        return await request.app.state.parser.interpret(body.text)
    except (ClarificationRequired, MissingBudget) as e:
        raise HTTPException(422, str(e)) from e
    except InterpretationUnavailable as e:
        raise HTTPException(503, str(e)) from e


@router.get("/catalog", response_model=list[Candidate])
async def catalog(request: Request):
    return [c for c in await request.app.state.repository.candidates() if c.is_active]


@router.post("/catalog/research", response_model=ResearchResult)
async def research_model(request: Request, body: ResearchRequest, authorization: str | None = Header(None)):
    actor = admin_from_header(request.app.state.settings.jwt_secret.get_secret_value(), authorization)
    name = " ".join(body.name.split())
    if sum(character.isalnum() for character in name) < 3:
        raise HTTPException(422, "Введите название модели")
    research_lock = request.app.state.research_lock
    if research_lock.locked():
        raise HTTPException(429, "Уже проверяется другая модель. Повторите после завершения.")
    async with research_lock:
        repo = request.app.state.repository
        try:
            existing = await repo.candidates()
            checks = await repo.price_checks()
            known_listings = tuple(dict.fromkeys(item for row in existing
                if row.is_active and row.name.casefold() == name.casefold()
                for item in checks.get(row.offer_id, ((), None))[0]))
            content, sources, price_sources = await request.app.state.catalog_research.collect(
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
    idempotency_key: str | None = Header(None, max_length=128),
):
    try:
        result, created = await SelectionService(request.app.state.repository, web_check=request.app.state.live_check).create(body, idempotency_key)
    except ProfileNotConfirmed as e:
        raise HTTPException(422, str(e)) from e
    except IdempotencyConflict as e:
        raise HTTPException(409, str(e)) from e
    response.status_code = 201 if created else 200
    return result


@router.get("/selections/{selection_id}", response_model=Selection)
async def get_selection(request: Request, selection_id: str):
    result = await request.app.state.repository.selection(selection_id)
    if result is None:
        raise HTTPException(404, "Подборка не найдена")
    return result


@router.get("/selections/{selection_id}/alternatives", response_model=AlternativeResults)
async def get_alternatives(request: Request, selection_id: str):
    repo = request.app.state.repository
    result = await repo.selection(selection_id)
    if result is None:
        raise HTTPException(404, "Подборка не найдена")
    return AlternativeResults(items=await SelectionService(repo).alternatives(result))


@router.post("/auth/token", response_model=TokenResponse)
async def login(request: Request, body: Login):
    settings = request.app.state.settings
    valid = password_matches(request.app.state.admin_hash, body.password)
    if not valid or body.email != settings.admin_email:
        raise HTTPException(401, "Неверные данные для входа")
    return TokenResponse(access_token=token(settings.jwt_secret.get_secret_value(), body.email))


@router.patch("/catalog/{model_id}")
async def exclude(request: Request, model_id: str, authorization: str | None = Header(None)):
    admin_from_header(request.app.state.settings.jwt_secret.get_secret_value(), authorization)
    if not await request.app.state.repository.exclude(model_id):
        raise HTTPException(404, "Модель не найдена")
    return {"id": model_id, "is_active": False}


@router.post("/imports", status_code=201, response_model=ImportReport, responses={202: {"model": ImportReport}})
async def upload(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    kind: str = Form("catalog"),
    authorization: str | None = Header(None),
):
    actor = admin_from_header(request.app.state.settings.jwt_secret.get_secret_value(), authorization)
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
    repo = request.app.state.repository
    await repo.create_import(ident, kind, text, file.filename or "import.csv", actor)
    if request.app.state.settings.async_import:
        # Publication is best effort; the worker's pending scan restores any lost wakeup.
        try:
            await request.app.state.broker.publish(ident)
        except Exception:
            structlog.get_logger().warning("import_wakeup_unavailable")
        response.status_code = 202
        return ImportReport(id=ident, status="uploaded")
    return await repo.process_import(ident)


@router.get("/imports/{import_id}", response_model=ImportReport)
async def report(request: Request, import_id: str, authorization: str | None = Header(None)):
    admin_from_header(request.app.state.settings.jwt_secret.get_secret_value(), authorization)
    result = await request.app.state.repository.report(import_id)
    if result is None:
        raise HTTPException(404, "Загрузка не найдена")
    return result
