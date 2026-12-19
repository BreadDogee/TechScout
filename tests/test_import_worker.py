from unittest.mock import AsyncMock

import pytest

from techscout.workers import imports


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
