"""Operational controls. DB cases need a dedicated, migrated test database."""

import asyncio
from contextlib import asynccontextmanager
import math
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import asyncpg
import httpx
from prometheus_client.parser import text_string_to_metric_families
from pydantic import SecretStr
import pytest
import pytest_asyncio
from structlog.contextvars import bound_contextvars

from techscout.adapters import postgres
from techscout.adapters.memory import MemoryRepository
from techscout.api.auth import token
from techscout.api.limits import MAX_REQUEST
from techscout.app import create_app
from techscout.config import Settings
from techscout.runtime_role import grant_access

pytestmark = pytest.mark.asyncio
ACTOR = "operator@example.test"
SECRET = "x" * 40


@pytest_asyncio.fixture
async def api():
    settings = Settings(
        _env_file=None,
        environment="test",
        backend="memory",
        jwt_secret=SECRET,
        admin_email=ACTOR,
        admin_password="",
        probe_timeout=0.05,
    )
    app = create_app(settings, repository=MemoryRepository())
    app.state.live_check = None
    transport = httpx.ASGITransport(app=app, client=("192.0.2.15", 1234))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield app.state, client


def assert_problem(response, status):
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["status"] == status
    assert response.json()["request_id"] == response.headers["x-request-id"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"


def metric(text, name, **labels):
    samples = [
        sample.value
        for family in text_string_to_metric_families(text)
        for sample in family.samples
        if sample.name == name and sample.labels == labels
    ]
    assert len(samples) == 1, (name, labels)
    return samples[0]


@pytest.mark.parametrize("length", [str(MAX_REQUEST + 1), "-1", "x", "9" * 13])
async def test_invalid_or_oversized_content_length_is_rejected_before_parsing(api, length):
    _, client = api
    response = await client.post(
        "/v1/imports", headers={"Content-Length": length, "X-Request-Id": "upload-check"}, content=b""
    )
    assert_problem(response, 413)
    assert response.headers["x-request-id"] == "upload-check"


@pytest.mark.parametrize("extra", [0, 1])
async def test_streaming_body_limit_counts_all_chunks_without_content_length(api, extra):
    _, client = api

    async def chunks():
        body = b'{"confirmed":true,"budget_rub":10}'
        yield body
        yield b" " * (MAX_REQUEST - len(body))
        if extra:
            yield b" "

    response = await client.post(
        "/v1/selections", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert "content-length" not in response.request.headers
    if extra:
        assert_problem(response, 413)
    else:
        assert response.status_code == 201


async def test_settings_secrets_are_masked_in_serialization_and_status_pages():
    marker = "test-private-setting-"
    values = {
        name: marker + name for name, field in Settings.model_fields.items() if field.annotation is SecretStr
    }
    assert {"jwt_secret", "admin_password", "database_url", "openrouter_key"} <= values.keys()
    settings = Settings(_env_file=None, environment="test", backend="memory", **values)
    for text in (
        repr(settings),
        str(settings),
        settings.model_dump_json(),
        str(settings.model_dump(mode="json")),
    ):
        assert marker not in text
    app = create_app(settings, repository=MemoryRepository())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for path in ("/version", "/ready", "/metrics"):
            response = await client.get(path)
            assert response.status_code == 200
            assert marker not in response.text


async def test_problem_details_do_not_expose_private_data(api, capsys):
    state, client = api
    marker = "private-database-detail"
    state.repository.candidates = AsyncMock(side_effect=RuntimeError(marker))
    response = await client.get("/v1/catalog", headers={"X-Request-Id": "a" * 129})
    assert_problem(response, 500)
    assert str(UUID(response.headers["x-request-id"])) == response.headers["x-request-id"]
    assert marker not in response.text
    logs = capsys.readouterr().out
    assert "request_failed" in logs and marker not in logs
    assert (await client.get("/health", headers={"X-Request-Id": "b" * 128})).headers[
        "x-request-id"
    ] == "b" * 128


async def test_anonymous_write_and_unexpected_profile_field_never_reach_storage(api):
    state, client = api
    state.repository.exclude = AsyncMock()
    state.repository.save_selection = AsyncMock()
    assert_problem(await client.patch("/v1/catalog/private"), 401)
    invalid = await client.post("/v1/selections", json={"confirmed": True, "budget_rub": 20, "role": "admin"})
    assert_problem(invalid, 422)
    state.repository.exclude.assert_not_awaited()
    state.repository.save_selection.assert_not_awaited()


async def test_login_quota_uses_peer_address_and_stops_before_password_check(api, monkeypatch):
    state, client = api
    state.pool = object()
    consume = AsyncMock(side_effect=[(10, 17), (11, 16)])
    verify = Mock(return_value=True)
    monkeypatch.setattr(postgres, "consume_quota", consume)
    monkeypatch.setattr("techscout.api.v1.password_matches", verify)
    body = {"email": ACTOR, "password": "test"}
    accepted = await client.post("/v1/auth/token", json=body)
    assert accepted.status_code == 200
    assert accepted.headers["ratelimit-remaining"] == "0"
    denied = await client.post("/v1/auth/token", json=body, headers={"X-Forwarded-For": "192.0.2.77"})
    assert_problem(denied, 429)
    assert denied.headers["ratelimit-limit"] == "10"
    assert denied.headers["ratelimit-remaining"] == "0"
    assert denied.headers["retry-after"] == denied.headers["ratelimit-reset"] == "16"
    consume.assert_awaited_with(state.pool, "login", "192.0.2.15")
    verify.assert_called_once()


@pytest.mark.parametrize("operation,limit", [("import", 20), ("research", 6)])
async def test_admin_quota_is_charged_to_authenticated_actor(api, monkeypatch, operation, limit):
    state, client = api
    state.pool = object()
    consume = AsyncMock(return_value=(limit + 1, 9))
    monkeypatch.setattr(postgres, "consume_quota", consume)
    if operation == "import":
        path, payload = "/v1/imports", {"files": {"file": ("test.csv", b"data")}}
    else:
        path, payload = "/v1/catalog/research", {"json": {"name": "Test"}}
    assert_problem(await client.post(path, **payload), 401)
    consume.assert_not_awaited()
    response = await client.post(path, headers={"Authorization": f"Bearer {token(SECRET, ACTOR)}"}, **payload)
    assert_problem(response, 429)
    assert response.headers["ratelimit-limit"] == str(limit)
    assert response.headers["retry-after"] == "9"
    consume.assert_awaited_once_with(state.pool, operation, ACTOR)


async def test_metrics_group_dynamic_routes_unknown_methods_and_idempotent_replays(api):
    _, client = api
    for ident in ("private-model-one", "private-model-two"):
        assert (await client.get(f"/v1/selections/{ident}")).status_code == 404
        assert (await client.request("CUSTOM", f"/unknown/{ident}")).status_code == 404

    payload = {"confirmed": True, "budget_rub": 10}
    headers = {"Idempotency-Key": "private-key", "X-Request-Id": "private-trace"}
    for expected in (201, 200):
        assert (await client.post("/v1/selections", json=payload, headers=headers)).status_code == expected

    text = (await client.get("/metrics")).text
    assert "private-" not in text and "CUSTOM" not in text
    counter = "techscout_http_requests_total"
    assert metric(text, counter, method="GET", route="/v1/selections/{selection_id}", status="404") == 2
    assert metric(text, counter, method="OTHER", route="unmatched", status="404") == 2
    assert metric(text, "techscout_selections_total", result="empty") == 1
    assert (
        metric(
            text,
            "techscout_http_duration_seconds_bucket",
            method="POST",
            route="/v1/selections",
            outcome="success",
            le="0.3",
        )
        >= 0
    )


async def test_readiness_distinguishes_optional_outage_from_database_timeout(api):
    state, client = api
    checks = (await client.get("/ready")).json()["checks"]
    assert checks == {"database": "ok", "cache": "disabled", "broker": "disabled"}
    state.cache = SimpleNamespace(ping=AsyncMock(return_value=False))
    state.broker = SimpleNamespace(probe=AsyncMock(side_effect=ConnectionError("sensitive")))
    degraded = await client.get("/ready")
    assert degraded.status_code == 200 and degraded.json()["status"] == "degraded"
    assert degraded.json()["checks"] == {"database": "ok", "cache": "down", "broker": "down"}
    assert "sensitive" not in degraded.text
    text = (await client.get("/metrics")).text
    assert math.isnan(metric(text, "techscout_queue_messages", queue="imports"))
    assert metric(text, "techscout_dependency_up", dependency="cache") == 0

    state.repository.ready = asyncio.Event().wait
    unavailable = await asyncio.wait_for(client.get("/ready"), timeout=2)
    assert unavailable.status_code == 503 and unavailable.json()["status"] == "unavailable"
    assert unavailable.json()["checks"]["database"] == "down"
    assert (await client.get("/health")).json() == {"status": "ok"}


@pytest_asyncio.fixture
async def conn():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a dedicated test database with migrations applied")
    connection = await asyncpg.connect(url, command_timeout=5)
    try:
        transaction = connection.transaction()
        await transaction.start()
        try:
            yield connection
        finally:
            await transaction.rollback()
    finally:
        await connection.close()


@pytest.mark.integration
async def test_postgres_quota_separates_operations_and_subjects_and_resets_at_one_minute(conn):
    source = str(uuid4())
    assert tuple(await postgres.consume_quota(conn, "login", source)) == (1, 60)
    assert tuple(await postgres.consume_quota(conn, "login", source)) == (2, 60)
    assert tuple(await postgres.consume_quota(conn, "login", str(uuid4()))) == (1, 60)
    assert tuple(await postgres.consume_quota(conn, "import", source)) == (1, 60)
    # PostgreSQL now() is fixed for the outer transaction. No wall-clock sleeps.
    await conn.execute(
        "UPDATE request_quotas SET started_at=now()-interval '60 seconds' WHERE operation='login' AND subject=$1",
        postgres.uid(source),
    )
    assert tuple(await postgres.consume_quota(conn, "login", source)) == (1, 60)


@pytest.mark.integration
async def test_runtime_role_can_append_audit_but_cannot_read_change_or_erase_it(conn):
    # Both bootstrap and SET LOCAL disappear when the fixture rolls back.
    if not await conn.fetchval("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='techscout_runtime')"):
        await conn.execute("CREATE ROLE techscout_runtime NOLOGIN")
    await grant_access(conn)
    await conn.execute("SET LOCAL ROLE techscout_runtime")
    assert await conn.fetchval("SELECT current_user") == "techscout_runtime"
    await conn.execute(
        "INSERT INTO audit_events(actor_id,action,target_id,request_id) VALUES($1,'import_created',$2,'test')",
        uuid4(),
        uuid4(),
    )
    assert await conn.fetchval("SELECT has_table_privilege('imports','INSERT')")
    assert not await conn.fetchval("SELECT has_schema_privilege('public','CREATE')")
    assert not await conn.fetchval("SELECT has_table_privilege('audit_events','TRUNCATE')")
    for statement in (
        "SELECT * FROM audit_events LIMIT 1",
        "UPDATE audit_events SET request_id='changed' WHERE false",
        "DELETE FROM audit_events WHERE false",
    ):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with conn.transaction():
                await conn.execute(statement)


@pytest.mark.integration
async def test_audit_failure_rolls_back_import_and_exclusion_with_the_business_change(conn):
    @asynccontextmanager
    async def acquire():
        # Repository transactions become savepoints within the test transaction.
        yield conn

    repo = postgres.PostgresRepository(SimpleNamespace(acquire=acquire))
    actor = f"{uuid4()}@example.test"
    upload, model = uuid4(), uuid4()
    await conn.execute(
        "INSERT INTO phone_models(id,slug,brand,name) VALUES($1,$2,'Sample','Test')", model, str(model)
    )
    params = (str(upload), "catalog", "data", "test.csv", actor)
    with bound_contextvars(request_id="x" * 129):
        with pytest.raises(asyncpg.StringDataRightTruncationError):
            await repo.create_import(*params)
        with pytest.raises(asyncpg.StringDataRightTruncationError):
            await repo.exclude(str(model), actor=actor)
    assert not await conn.fetchval("SELECT true FROM imports WHERE id=$1", upload)
    assert not await conn.fetchval("SELECT true FROM admins WHERE email=$1", actor)
    assert await conn.fetchval("SELECT is_active FROM phone_models WHERE id=$1", model)
    assert not await conn.fetchval("SELECT true FROM audit_events WHERE target_id IN ($1,$2)", upload, model)

    with bound_contextvars(request_id="a" * 128):
        await repo.create_import(*params)
    with bound_contextvars(request_id="exclude-1"):
        assert await repo.exclude(str(model), actor=actor)
        assert not await repo.exclude(str(uuid4()), actor=actor)
    assert await conn.fetchval("SELECT uploaded_by FROM imports WHERE id=$1", upload) == postgres.uid(actor)
    assert not await conn.fetchval("SELECT is_active FROM phone_models WHERE id=$1", model)
    rows = await conn.fetch(
        "SELECT action,target_id,request_id FROM audit_events WHERE actor_id=$1 ORDER BY action",
        postgres.uid(actor),
    )
    assert [tuple(row) for row in rows] == [
        ("import_created", upload, "a" * 128),
        ("model_excluded", model, "exclude-1"),
    ]
