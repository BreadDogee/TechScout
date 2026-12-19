import pytest
from fastapi.testclient import TestClient
from techscout.app import create_app
from techscout.config import Settings
from techscout.adapters.memory import MemoryRepository
from techscout.adapters.demo import demo_candidates


@pytest.fixture
def client():
    settings = Settings(environment="test", admin_password="test-only-password", jwt_secret="x" * 40)
    with TestClient(create_app(settings, repository=MemoryRepository(demo_candidates()))) as c:
        yield c


def test_health_ready_version(client):
    for path in ["/health", "/ready", "/version"]:
        r = client.get(path)
        assert r.status_code == 200 and r.headers["X-Request-Id"]


def test_repository_dependency_override_reaches_catalog_and_selections(client, monkeypatch):
    from techscout.api.dependencies import get_repository

    monkeypatch.setitem(client.app.dependency_overrides, get_repository, lambda: MemoryRepository([]))

    assert client.get("/v1/catalog").json() == []
    result = client.post("/v1/selections", json={"budget_rub": 30000, "confirmed": True})
    assert result.status_code == 201
    assert result.json()["status"] == "empty"


@pytest.mark.parametrize("budget", [0, -1, "abc"])
def test_bad_budget(client, budget):
    r = client.post("/v1/selections", json={"budget_rub": budget, "confirmed": True})
    assert r.status_code == 422 and r.headers["content-type"].startswith("application/problem+json")


def test_unconfirmed_profile(client):
    assert client.post("/v1/selections", json={"budget_rub": 30000}).status_code == 422


def test_unlimited_selection_requires_an_explicit_null_budget(client):
    assert client.post("/v1/selections", json={"confirmed": True}).status_code == 422
    response = client.post("/v1/selections", json={"budget_rub": None, "confirmed": True})
    result = response.json()
    assert response.status_code == 201 and result["status"] == "found"
    assert result["profile"]["budget_rub"] is None
    assert result["items"][0]["explanation"][0] == "Подбор без лимита цены."
    assert client.get("/v1/selections/" + result["id"]).json() == result


def test_anonymous_selection(client):
    r = client.post("/v1/selections", json={"budget_rub": 30000, "confirmed": True}, headers={"Idempotency-Key":"a"})
    assert r.status_code == 201
    assert 1 <= len(r.json()["items"]) <= 3
    assert all(x["candidate"]["is_demo"] for x in r.json()["items"])
    duplicate = client.post("/v1/selections", json={"budget_rub": 30000, "confirmed": True}, headers={"Idempotency-Key":"a"})
    assert duplicate.status_code == 200 and duplicate.json()["id"] == r.json()["id"]
    assert client.get('/v1/selections/' + r.json()["id"]).json() == r.json()


def test_llm_fallback(client):
    assert client.post("/v1/profiles/interpretations", json={"text":"до 20000"}).status_code == 503
    assert client.post("/v1/profiles/interpretations", json={"text":" "}).status_code == 422


def test_alternatives_are_separate_from_the_exact_result(client):
    result = client.post("/v1/selections", json={"budget_rub": 1, "confirmed": True}).json()
    assert result["status"] == "empty" and result["items"] == []
    path = "/v1/selections/" + result["id"]
    alternatives = client.get(path + "/alternatives").json()["items"]
    assert len(alternatives) == 3 and all(item["mismatches"] for item in alternatives)
    assert client.get(path).json() == result


@pytest.mark.asyncio
@pytest.mark.parametrize("remote", [True, False])
async def test_profile_interpreter_accepts_filters_from_both_providers(monkeypatch, remote):
    import json
    import httpx
    from techscout.adapters.openrouter import ProfileInterpreter

    content = json.dumps({
        "budget_rub": 30000,
        "filters": {"main_camera": {"mode": "require"}, "os_responsiveness": {"mode": "require"}},
        "confirmed": True,
    })

    def respond(request):
        body = json.loads(request.content)
        assert body["messages"][-1]["content"] == "до 30к руб хршая камера, быстрая ос"
        if remote:
            assert request.headers["Authorization"] == "Bearer test-key"
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
        assert request.url.path == "/api/chat"
        return httpx.Response(200, json={"message": {"content": content}})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **args: async_client(transport=httpx.MockTransport(respond), **args))
    interpreter = ProfileInterpreter(
        "test-key" if remote else "", "gemini",
        ollama_url="http://localhost:11434", ollama_model="gemma4",
    )
    profile = await interpreter.interpret("до 30к руб хршая камера, быстрая ос")
    assert profile.budget_rub == 30000 and not profile.confirmed
    assert set(profile.filters) == {"main_camera", "os_responsiveness"}


@pytest.mark.asyncio
@pytest.mark.parametrize("unlimited", [True, False])
async def test_profile_interpreter_distinguishes_unlimited_from_missing(monkeypatch, unlimited):
    import json
    import httpx
    from techscout.adapters.openrouter import ProfileInterpreter
    from techscout.domain.errors import MissingBudget

    content = json.dumps({
        "budget_rub": None, "unlimited_budget": unlimited,
        "filters": {"ios": {"mode": "exclude"}, "ultrawide": {"mode": "require"}},
    })
    def reply(request):
        return httpx.Response(200, json={"message": {"content": content}})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **args: async_client(transport=httpx.MockTransport(reply), **args))
    interpreter = ProfileInterpreter("", "", ollama_url="http://localhost:11434", ollama_model="gemma4")
    if unlimited:
        profile = await interpreter.interpret("открытая ос, сильный ширик, бюджет неограничен")
        assert profile.budget_rub is None and not profile.confirmed
        assert set(profile.filters) == {"ios", "ultrawide"}
    else:
        with pytest.raises(MissingBudget):
            await interpreter.interpret("открытая ос, сильный ширик")


def test_import_auth_and_rows(client):
    csv = b"model_id,offer_id,name,sku,storage_gb,region,price_rub,delivery_rub\nm1,o1,Example,s1,128,global,100,10\nm2,o2,Example,s2,0,global,100,10\n"
    assert client.post("/v1/imports", files={"file": ("demo.csv", csv)}).status_code == 401
    auth = client.post("/v1/auth/token", json={"email":"admin@example.test","password":"test-only-password"})
    assert auth.status_code == 200
    headers = {"Authorization": "Bearer " + auth.json()["access_token"]}
    r = client.post("/v1/imports", files={"file":("demo.csv",csv)}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["accepted_count"] == 1 and r.json()["rejected_count"] == 1
    assert client.get('/v1/imports/' + r.json()["id"], headers=headers).json() == r.json()
    assert client.patch('/v1/catalog/m1', headers=headers).status_code == 200
    assert all(c["model_id"] != "m1" for c in client.get("/v1/catalog").json())


def test_bad_login(client):
    assert client.post("/v1/auth/token", json={"email":"admin@example.test","password":"bad"}).status_code == 401


@pytest.mark.parametrize("broker_unavailable", [False, True])
def test_async_import_keeps_durable_job_when_broker_is_unavailable(client, monkeypatch, broker_unavailable):
    from unittest.mock import AsyncMock

    from techscout.api.dependencies import get_api_settings, get_import_broker

    settings = client.app.state.settings.model_copy(update={"async_import": True})
    broker = AsyncMock()
    if broker_unavailable:
        broker.publish.side_effect = OSError("broker unavailable")
    monkeypatch.setitem(client.app.dependency_overrides, get_api_settings, lambda: settings)
    monkeypatch.setitem(client.app.dependency_overrides, get_import_broker, lambda: broker)
    auth = client.post("/v1/auth/token", json={"email": "admin@example.test", "password": "test-only-password"})
    headers = {"Authorization": "Bearer " + auth.json()["access_token"]}
    csv = "model_id,offer_id,name,sku,storage_gb,region,price_rub,delivery_rub\nm1,o1,Example,s1,128,global,100,10\n"

    response = client.post("/v1/imports", files={"file": ("demo.csv", csv)}, headers=headers)

    assert response.status_code == 202
    import_id = response.json()["id"]
    assert response.json()["status"] == "uploaded"
    broker.publish.assert_awaited_once_with(import_id)
    assert client.get(f"/v1/imports/{import_id}", headers=headers).json()["status"] == "uploaded"


def test_metrics(client):
    client.get('/health')
    assert "techscout_http_requests_total" in client.get('/metrics').text


def test_role_and_expired_token(client):
    import jwt
    from datetime import datetime, timedelta, timezone
    def bearer(role, expires):
        return {'Authorization':'Bearer '+jwt.encode({'sub':'someone','role':role,'exp':expires,'iss':'techscout','aud':'techscout-admin'},'x'*40,algorithm='HS256')}
    now=datetime.now(timezone.utc)
    assert client.get('/v1/imports/missing',headers=bearer('buyer',now+timedelta(minutes=1))).status_code == 403
    assert client.get('/v1/imports/missing',headers=bearer('admin',now-timedelta(seconds=1))).status_code == 401


def test_text_too_long(client):
    assert client.post('/v1/profiles/interpretations',json={'text':'а'*1001}).status_code == 422


def test_missing_budget_mapping():
    from techscout.domain.errors import MissingBudget
    class Parser:
        async def interpret(self,text):
            raise MissingBudget('Укажите бюджет')
    with TestClient(create_app(Settings(environment='test'),parser=Parser())) as client:
        assert client.post('/v1/profiles/interpretations',json={'text':'хочу телефон'}).status_code == 422


def test_import_malformed_short_row():
    from techscout.services.imports import parse_rows
    _, rows = parse_rows('model_id,offer_id,name,sku,storage_gb,region,price_rub,delivery_rub\nm1,o1')
    assert rows[0].status == 'rejected'
