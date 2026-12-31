import asyncio
import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import aio_pika
import asyncpg
import pytest

from techscout.adapters.broker import Broker, DEAD_QUEUE, IMPORT_QUEUE
from techscout.domain.models import ImportReport
from techscout.workers import imports

pytestmark = pytest.mark.asyncio


def delivery():
    ident = str(uuid4())
    channel = MagicMock()
    channel.default_exchange.publish = AsyncMock()
    message = AsyncMock(
        body=json.dumps({"import_id": ident}).encode(),
        message_id=ident,
        routing_key="import.uploaded",
        content_type="application/json",
    )
    return ident, channel, message


@pytest.mark.parametrize("bad_body", [b"{", b"{}", b"[]", b'{"import_id":42}', b'{"import_id":"oops"}'])
async def test_bad_notification_confirmed_in_dlq_before_ack(bad_body):
    _, channel, message = delivery()
    message.body = bad_body
    repo = AsyncMock()

    async def publish(copy, **kwargs):
        assert kwargs["routing_key"] == DEAD_QUEUE and kwargs["mandatory"]
        assert copy.delivery_mode == aio_pika.DeliveryMode.PERSISTENT
        assert copy.body == bad_body and copy.message_id == message.message_id
        headers = copy.headers
        assert headers["x-original-routing-key"] == message.routing_key
        assert headers["x-failure-kind"] == "InvalidMessage"
        assert headers["x-failure-reason"] and headers["x-attempts"] == 1
        assert datetime.fromisoformat(headers["x-failed-at"]).tzinfo is not None
        message.ack.assert_not_awaited()

    channel.default_exchange.publish.side_effect = publish
    await imports.handle_message(repo, channel, message)
    repo.process_import.assert_not_awaited()
    channel.default_exchange.publish.assert_awaited_once()
    message.ack.assert_awaited_once()
    message.nack.assert_not_awaited()


async def test_transient_db_error_retries_and_recovers(monkeypatch):
    ident, channel, message = delivery()
    repo = AsyncMock()
    repo.process_import.side_effect = [
        asyncpg.DeadlockDetectedError("deadlock"),
        TimeoutError(),
        ImportReport(id=ident, status="completed"),
    ]
    wait = AsyncMock()
    monkeypatch.setattr(imports.asyncio, "sleep", wait)
    monkeypatch.setattr(imports.random, "uniform", lambda low, high: high)
    await imports.handle_message(repo, channel, message)
    assert [call.args[0] for call in wait.await_args_list] == [1, 2]
    assert repo.process_import.await_count == 3
    repo.mark_import_failed.assert_not_awaited()
    channel.default_exchange.publish.assert_not_awaited()
    message.ack.assert_awaited_once()


@pytest.mark.parametrize("error, attempts", [(ValueError("row_secret"), 1), (OSError("db_secret"), 2)])
async def test_retry_limit_and_sanitized_error(monkeypatch, error, attempts, capsys):
    ident, channel, message = delivery()
    repo = AsyncMock()
    repo.process_import.side_effect = error
    repo.mark_import_failed.return_value = True
    monkeypatch.setattr(imports.asyncio, "sleep", AsyncMock())
    await imports.handle_message(repo, channel, message, max_attempts=2)
    assert repo.process_import.await_count == attempts
    repo.mark_import_failed.assert_awaited_once_with(ident)
    copy = channel.default_exchange.publish.await_args.args[0]
    assert copy.headers["x-attempts"] == attempts
    assert copy.headers["x-failure-kind"] == type(error).__name__
    assert str(error) not in copy.headers["x-failure-reason"]
    assert str(error) not in capsys.readouterr().out
    message.ack.assert_awaited_once()


async def test_failed_dlq_publish_keeps_original_message(monkeypatch):
    _, channel, message = delivery()
    message.body = b"not json"
    channel.default_exchange.publish.side_effect = TimeoutError()
    monkeypatch.setattr(imports.asyncio, "sleep", AsyncMock())
    await imports.handle_message(AsyncMock(), channel, message)
    message.nack.assert_awaited_once_with(requeue=True)
    message.ack.assert_not_awaited()


async def test_cannot_record_terminal_status_keeps_original_message(monkeypatch):
    _, channel, message = delivery()
    repo = AsyncMock()
    repo.process_import.side_effect = ValueError()
    repo.mark_import_failed.side_effect = OSError()
    monkeypatch.setattr(imports.asyncio, "sleep", AsyncMock())
    await imports.handle_message(repo, channel, message)
    message.nack.assert_awaited_once_with(requeue=True)
    message.ack.assert_not_awaited()
    channel.default_exchange.publish.assert_not_awaited()


async def test_concurrent_worker_won_the_race():
    ident, channel, message = delivery()
    repo = AsyncMock()
    repo.process_import.side_effect = RuntimeError()
    repo.mark_import_failed.return_value = False
    repo.report.return_value = ImportReport(id=ident, status="completed")
    await imports.handle_message(repo, channel, message)
    message.ack.assert_awaited_once()
    channel.default_exchange.publish.assert_not_awaited()


@pytest.mark.parametrize("known", [False, True])
async def test_unknown_or_failed_job_goes_to_dlq_without_another_attempt(known):
    ident, channel, message = delivery()
    repo = AsyncMock()
    repo.process_import.return_value = ImportReport(id=ident, status="failed") if known else None
    await imports.handle_message(repo, channel, message)
    repo.process_import.assert_awaited_once_with(ident)
    repo.mark_import_failed.assert_not_awaited()
    copy = channel.default_exchange.publish.await_args.args[0]
    assert copy.headers["x-failure-kind"] == ("ImportAlreadyFailed" if known else "UnknownImport")


async def test_passive_probes_share_a_connection_and_do_not_create_queues(monkeypatch):
    connection = MagicMock(is_closed=False)
    channel = connection.channel.return_value.__aenter__.return_value

    async def inspect_queue(name, **kwargs):
        assert kwargs["passive"] and not kwargs["robust"]
        queue = MagicMock()
        queue.declaration_result.message_count = {IMPORT_QUEUE: 4, DEAD_QUEUE: 1}[name]
        return queue

    channel.declare_queue = AsyncMock(side_effect=inspect_queue)
    connect = AsyncMock(return_value=connection)
    monkeypatch.setattr(aio_pika, "connect_robust", connect)
    broker = Broker("amqp://localhost/")
    assert await asyncio.gather(broker.probe(), broker.probe()) == [{"imports": 4, "dlq": 1}] * 2
    connect.assert_awaited_once()
    assert channel.declare_queue.await_count == 4
    channel.declare_queue.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        await broker.probe()


async def test_shutdown_drains_active_job_before_closing_channel(monkeypatch):
    _, channel, message = delivery()
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    connection.channel = AsyncMock(return_value=channel)
    channel.set_qos = AsyncMock()
    queue = AsyncMock()
    stop, started, release, cancelled = (asyncio.Event() for _ in range(4))

    async def register(callback):
        await callback(message)
        return "test-consumer"

    async def process(*args, **kwargs):
        started.set()
        await release.wait()
        await message.ack()

    async def cancel(tag):
        assert tag == "test-consumer"
        cancelled.set()

    queue.consume.side_effect = register
    queue.cancel.side_effect = cancel
    monkeypatch.setattr(aio_pika, "connect_robust", AsyncMock(return_value=connection))
    monkeypatch.setattr(imports, "declare_import_topology", AsyncMock(return_value=(None, queue)))
    monkeypatch.setattr(imports, "handle_message", process)
    async with asyncio.timeout(3):
        running = asyncio.create_task(imports.consume(AsyncMock(), stop, "amqp://localhost", 3))
        try:
            await started.wait()
            stop.set()
            await cancelled.wait()
            connection.__aexit__.assert_not_awaited()
            message.ack.assert_not_awaited()
        finally:
            release.set()
            await running
    connection.__aexit__.assert_awaited_once()
    message.ack.assert_awaited_once()
