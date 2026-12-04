import json
import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from techscout.app import create_app
from techscout.config import Settings


@pytest.fixture
def client():
    with TestClient(create_app(Settings(_env_file=None))) as test_client:
        yield test_client


def test_health_logs_request_id(client, caplog):
    with caplog.at_level(logging.INFO, logger="techscout"):
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    event = json.loads(caplog.records[-1].message)
    assert event["request_id"] == response.headers["X-Request-Id"]
    assert event["route"] == "/health"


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
