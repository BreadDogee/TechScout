"""Run only against a dedicated test database, with migrations applied."""

import asyncio
import json
import os
import socket
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import aio_pika
import asyncpg
import httpx
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from techscout.adapters import broker
from techscout.adapters.openrouter import ProfileInterpreter
from techscout.adapters.postgres import PostgresRepository
from techscout.api.auth import token
from techscout.app import create_app
from techscout.config import Settings
from techscout.workers.imports import handle_message, process_with_retry, recover_once

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def repo():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a dedicated PostgreSQL test database")
    async with asyncpg.create_pool(url, command_timeout=5, min_size=1, max_size=4) as pool:
        yield PostgresRepository(pool)


def catalog(model_id):
    return (
        "model_id,offer_id,name,sku,storage_gb,region,price_rub,delivery_rub\n"
        f"{model_id},{uuid4()},Sample,{uuid4()},128,global,50000,10\n"
        f"{uuid4()},{uuid4()},Invalid,{uuid4()},0,global,50000,10\n"
    )


async def test_upload_survives_unreachable_broker_and_consumer_race(repo):
    # Bound but not listening: a real connection refusal without touching a running broker.
    with socket.socket() as offline:
        offline.bind(("127.0.0.1", 0))
        settings = Settings(
            _env_file=None,
            backend="postgres",
            environment="test",
            async_import=True,
            broker_url=f"amqp://127.0.0.1:{offline.getsockname()[1]}/",
            jwt_secret=str(uuid4()),
        )
        app = create_app(settings, repository=repo)
        jwt = token(settings.jwt_secret.get_secret_value(), settings.admin_email)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": f"Bearer {jwt}"},
            ) as client,
        ):
            upload = await client.post("/v1/imports", files={"file": ("recovery.csv", catalog(uuid4()))})
            assert upload.status_code == 202, upload.text
            ident = upload.json()["id"]
            assert (await repo.report(ident)).status == "uploaded"
            assert ident in await repo.pending()
            restarted = PostgresRepository(repo.pool)
            await recover_once(restarted, asyncio.Event())
            report = (await client.get(f"/v1/imports/{ident}")).json()
            assert report["status"] == "completed"
            assert (report["accepted_count"], report["rejected_count"]) == (1, 1)
            assert report["rows"][1]["reason"]
            # Two redeliveries after the worker has committed, including a late failure.
            again = await asyncio.gather(repo.process_import(ident), restarted.process_import(ident))
            assert all(r.model_dump(mode="json") == report for r in again)
            assert not await repo.mark_import_failed(ident)
            assert (await client.get(f"/v1/imports/{ident}")).json() == report


async def test_interrupted_transaction_rolls_back_and_two_workers_recover_once(repo, monkeypatch):
    ident, model_id = str(uuid4()), uuid4()
    await repo.create_import(ident, "catalog", catalog(model_id), "crash.csv", "worker@example.test")
    upsert = repo._upsert

    async def interrupted(*args):
        await upsert(*args)
        raise asyncio.CancelledError

    with monkeypatch.context() as patch:
        patch.setattr(repo, "_upsert", interrupted)
        with pytest.raises(asyncio.CancelledError):
            await process_with_retry(repo, ident)
    current = await repo.report(ident)
    assert current.status == "uploaded" and not current.rows
    assert not await repo.pool.fetchval("SELECT EXISTS(SELECT 1 FROM phone_models WHERE id=$1)", model_id)

    # A broker delivery competes with a fresh pending scan on a different connection.
    restarted = PostgresRepository(repo.pool)
    writes = 0

    async def count_writes(*args):
        nonlocal writes
        writes += 1
        await upsert(*args)

    monkeypatch.setattr(repo, "_upsert", count_writes)
    monkeypatch.setattr(restarted, "_upsert", count_writes)
    first, second = await asyncio.gather(repo.process_import(ident), restarted.process_import(ident))
    assert writes == 1
    assert first == second
    assert (first.status, first.accepted_count, first.rejected_count) == ("completed", 1, 1)
    assert await repo.pool.fetchval("SELECT count(*) FROM import_rows WHERE import_id=$1", UUID(ident)) == 2


async def test_permanent_failure_does_not_block_following_pending_job(repo, monkeypatch):
    broken, good = str(uuid4()), str(uuid4())
    for ident in (broken, good):
        await repo.create_import(ident, "catalog", catalog(uuid4()), "jobs.csv", "worker@example.test")
    upsert = repo._upsert
    calls = 0

    async def fail_one_job(conn, candidate, ident):
        nonlocal calls
        if str(ident) == broken:
            calls += 1
            raise ValueError("unrecoverable")
        await upsert(conn, candidate, ident)

    monkeypatch.setattr(repo, "_upsert", fail_one_job)
    await recover_once(repo, asyncio.Event())
    assert (await repo.report(good)).status == "completed"
    assert (await repo.process_import(broken)).status == "failed"
    assert broken not in await repo.pending()
    assert calls == 1


async def test_rabbitmq_redelivery_and_confirmed_dlq(repo, monkeypatch):
    url = os.getenv("TEST_BROKER_URL")
    if not url:
        pytest.skip("Requires a dedicated RabbitMQ test broker")
    namespace = f"test.{uuid4().hex}"
    monkeypatch.setattr(broker, "EVENT_EXCHANGE", namespace + ".events")
    monkeypatch.setattr(broker, "IMPORT_QUEUE", namespace + ".imports")
    monkeypatch.setattr(broker, "DEAD_QUEUE", namespace + ".dlq")
    publisher = broker.Broker(url)
    ident = str(uuid4())
    await repo.create_import(ident, "catalog", catalog(uuid4()), "live.csv", "worker@example.test")
    async with await aio_pika.connect(url, timeout=5) as connection:
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        exchange, queue = await broker.declare_import_topology(channel)
        dead = await channel.get_queue(broker.DEAD_QUEUE)
        try:
            await publisher.publish(ident)
            assert await publisher.probe() == {"imports": 1, "dlq": 0}
            message = await queue.get(timeout=5)
            assert json.loads(message.body)["import_id"] == message.message_id == ident
            # The work committed, but the first consumer did not acknowledge it.
            original = await repo.process_import(ident)
            await message.nack(requeue=True)
            async with asyncio.timeout(5):
                while (redelivery := await queue.get(fail=False)) is None:
                    await asyncio.sleep(0.05)
            assert redelivery.redelivered and redelivery.message_id == ident
            await handle_message(repo, channel, redelivery)
            report = await repo.report(ident)
            assert report == original
            assert (report.status, report.accepted_count, report.rejected_count) == ("completed", 1, 1)
            invalid = b'{"import_id":null}'
            await exchange.publish(aio_pika.Message(invalid), routing_key=broker.IMPORT_ROUTING_KEY)
            await handle_message(repo, channel, await queue.get(timeout=5))
            failure = await dead.get(timeout=5)
            assert failure.body == invalid
            assert failure.headers["x-attempts"] == 1
            assert failure.headers["x-failure-kind"] == "InvalidMessage"
            assert failure.headers["x-failed-at"]
            await failure.ack()
            assert await publisher.probe() == {"imports": 0, "dlq": 0}
        finally:
            await publisher.close()
            await queue.delete(if_empty=False, if_unused=False)
            await dead.delete(if_empty=False, if_unused=False)
            await exchange.delete(if_unused=False)


async def test_valkey_caches_only_drafts_and_separates_models(monkeypatch):
    url = os.getenv("TEST_CACHE_URL")
    if not url:
        pytest.skip("Requires a dedicated Valkey test instance")
    text = "Телефон до 50000 рублей"
    async with Redis.from_url(url, socket_timeout=1) as cache:
        interpreter = ProfileInterpreter("test", str(uuid4()), cache)
        complete = AsyncMock(return_value={"budget_rub": 50000})
        monkeypatch.setattr(interpreter, "complete", complete)
        written = []
        original_set = cache.set

        async def record_key(key, *args, **kwargs):
            written.append(key)
            return await original_set(key, *args, **kwargs)

        monkeypatch.setattr(cache, "set", record_key)
        try:
            draft = await interpreter.interpret(text)
            assert len(written) == 1 and text not in written[0]
            assert 86390 <= await cache.ttl(written[0]) <= 86400
            # Even an incorrectly stored confirmation must not bypass the buyer's decision.
            confirmed = draft.model_copy(update={"confirmed": True})
            await original_set(written[0], confirmed.model_dump_json(), ex=60)
            assert await interpreter.interpret(text) == draft
            complete.assert_awaited_once()
            interpreter.model = str(uuid4())
            assert await interpreter.interpret(text) == draft
            assert complete.await_count == 2 and len(set(written)) == 2
        finally:
            if written:
                await cache.delete(*written)


async def test_unreachable_cache_still_returns_a_draft(monkeypatch):
    with socket.socket() as offline:
        offline.bind(("127.0.0.1", 0))
        async with Redis(host="127.0.0.1", port=offline.getsockname()[1], socket_connect_timeout=1) as cache:
            interpreter = ProfileInterpreter("test", "test", cache)
            complete = AsyncMock(return_value={"budget_rub": 50000})
            monkeypatch.setattr(interpreter, "complete", complete)
            draft = await interpreter.interpret("Телефон до 50000 рублей")
            assert draft.budget_rub == 50000 and not draft.confirmed
            complete.assert_awaited_once()
