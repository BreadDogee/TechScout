from uuid import uuid4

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
from techscout.services.imports import MAX_BYTES, validate_file
from techscout.services.selection import SelectionService

router = APIRouter(prefix="/v1")


class TextInput(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900


@router.post("/profiles/interpretations", response_model=Profile)
async def interpret(request: Request, body: TextInput):
    if not body.text.strip():
        raise HTTPException(422, "Опишите задачу")
    try:
        return await request.app.state.parser.interpret(body.text)
    except (ClarificationRequired, MissingBudget) as e:
        raise HTTPException(422, str(e)) from e
    except InterpretationUnavailable as e:
        raise HTTPException(503, str(e)) from e


@router.get("/catalog", response_model=list[Candidate])
async def catalog(request: Request):
    return [c for c in await request.app.state.repository.candidates() if c.is_active]


@router.post("/selections", status_code=201, response_model=Selection, responses={200: {"model": Selection}})
async def create_selection(
    request: Request,
    body: Profile,
    response: Response,
    idempotency_key: str | None = Header(None, max_length=128),
):
    try:
        result, created = await SelectionService(request.app.state.repository).create(body, idempotency_key)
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


@router.post("/imports", status_code=201, response_model=ImportReport)
async def upload(
    request: Request,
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
    return await repo.process_import(ident)


@router.get("/imports/{import_id}", response_model=ImportReport)
async def report(request: Request, import_id: str, authorization: str | None = Header(None)):
    admin_from_header(request.app.state.settings.jwt_secret.get_secret_value(), authorization)
    result = await request.app.state.repository.report(import_id)
    if result is None:
        raise HTTPException(404, "Загрузка не найдена")
    return result
