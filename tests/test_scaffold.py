import json
from datetime import datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from techscout.app import create_app
from techscout.config import Settings


@pytest.fixture
def client():
    with TestClient(create_app(Settings(_env_file=None))) as test_client:
        yield test_client


def test_health_logs_request_id(client, capsys):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    event = json.loads(capsys.readouterr().out)
    assert event["request_id"] == str(UUID(response.headers["X-Request-Id"]))
    assert event["event"] == "request_handled"
    assert event["level"] == "info"
    assert datetime.fromisoformat(event["timestamp"]).utcoffset() == timedelta(0)
    assert event["method"] == "GET"
    assert event["route"] == "/health"
    assert event["status_code"] == 200
    assert event["duration_ms"] >= 0


def test_requests_keep_their_ids_and_log_only_the_route_template(client, capsys):
    first = client.get("/v1/selections/internal-id?token=private", headers={"X-Request-Id": "review-1"})
    second = client.get("/missing/private", headers={"X-Request-Id": "review-2"})
    output = capsys.readouterr().out
    events = [json.loads(line) for line in output.splitlines()]

    assert first.headers["X-Request-Id"] == events[0]["request_id"] == "review-1"
    assert events[0]["route"] == "/v1/selections/{selection_id}"
    assert second.headers["X-Request-Id"] == events[1]["request_id"] == "review-2"
    assert events[1]["route"] == "unmatched"
    assert events[1]["status_code"] == 404
    assert "private" not in output and "internal-id" not in output


def test_log_level_filters_request_logs_and_keeps_failures(capsys):
    app = create_app(Settings(_env_file=None, log_level="warning"))

    @app.get("/fault")
    async def fault():
        raise RuntimeError("internal detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/fault", headers={"X-Request-Id": "failure-1"}).status_code == 500

    output = capsys.readouterr().out
    event = json.loads(output)
    assert event["event"] == "request_failed"
    assert event["request_id"] == "failure-1"
    assert event["level"] == "error"
    assert event["status_code"] == 500
    assert "internal detail" not in output


def test_empty_catalog_and_selection(client):
    assert client.get("/v1/catalog").json() == []
    response = client.post("/v1/selections", json={"budget_rub": 30000, "confirmed": True})
    assert response.status_code == 200
    assert response.json() == {"id": None, "status": "empty", "items": [], "relax_hint": None}


def test_upload_returns_mock_counters(client):
    response = client.post("/v1/imports", files={"file": ("catalog.csv", "model\nExample\n", "text/csv")})
    assert response.status_code == 200
    assert response.json()["accepted_count"] == response.json()["rejected_count"] == 0


def test_validation(client):
    assert client.post("/v1/profiles/interpretations", json={"text": ""}).status_code == 422
    with pytest.raises(ValidationError):
        Settings(_env_file=None, port=0)
