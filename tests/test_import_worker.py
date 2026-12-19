import json
from unittest.mock import AsyncMock

import pytest

from techscout.workers import imports
from techscout.config import Settings


@pytest.mark.asyncio
@pytest.mark.parametrize("failures, expected", [(0, True), (2, True), (3, False)])
async def test_import_retries_only_until_success(monkeypatch, failures, expected):
    wait = AsyncMock()
    monkeypatch.setattr(imports.asyncio, "sleep", wait)
    repository = AsyncMock()
    outcomes = [OSError("temporary failure")] * failures
    if expected:
        outcomes.append(None)
    repository.process_import.side_effect = outcomes
    assert await imports.process_with_retry(repository, "import-id") is expected
    assert repository.process_import.await_count == len(outcomes)
    assert wait.await_count == min(failures, 2)


@pytest.mark.asyncio
async def test_worker_emits_broker_warning_as_structured_json(monkeypatch, capsys):
    callbacks = []
    loop = imports.asyncio.get_running_loop()
    monkeypatch.setattr(loop, "add_signal_handler", lambda signal, callback: callbacks.append(callback))
    monkeypatch.setattr(imports, "get_settings", lambda: Settings(_env_file=None, log_level="warning"))
    pool = AsyncMock()
    monkeypatch.setattr(imports.asyncpg, "create_pool", AsyncMock(return_value=pool))
    repository = AsyncMock()
    repository.pending.return_value = []
    monkeypatch.setattr(imports, "PostgresRepository", lambda pool: repository)

    async def unavailable(*args, **kwargs):
        callbacks[0]()
        raise OSError("private connection detail")

    monkeypatch.setattr(imports.aio_pika, "connect_robust", unavailable)
    await imports.main()

    output = capsys.readouterr().out
    event = json.loads(output)
    assert event["event"] == "broker_unavailable"
    assert event["level"] == "warning"
    assert event["timestamp"].endswith("Z")
    assert event["component"] == "import_worker"
    assert event["error_type"] == "OSError"
    assert "private connection detail" not in output
    pool.close.assert_awaited_once()
