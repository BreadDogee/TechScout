import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from techscout.app import create_app
from techscout.config import Settings


def test_health():
    with TestClient(create_app(Settings(environment="test"))) as c:
        r = c.get("/health")
        assert r.status_code == 200 and r.json() == {"status": "ok"}
        assert r.headers["X-Request-Id"]


def test_version():
    with TestClient(create_app(Settings(environment="test", version="test"))) as c:
        assert c.get("/version").json() == {"version": "test", "environment": "test"}


def test_request_id_links_json_log_response_and_metrics(capsys):
    with TestClient(create_app(Settings(environment="test", log_level="info"))) as client:
        response = client.get("/v1/selections/private-id?token=private", headers={"X-Request-Id": "demo-1"})
        output = capsys.readouterr().out
        metrics = client.get("/metrics").text

    event = json.loads(output)
    assert response.status_code == 404
    assert response.headers["X-Request-Id"] == response.json()["request_id"] == event["request_id"] == "demo-1"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert event["event"] == "request_handled"
    assert event["route"] == "/v1/selections/{selection_id}"
    assert event["status"] == 404
    assert "private" not in output
    assert 'techscout_http_requests_total{method="GET",route="/v1/selections/{selection_id}",status="404"} 1.0' in metrics


def test_unhandled_error_returns_problem_and_logs_request_id(capsys):
    app = create_app(Settings(environment="test", log_level="warning"))

    @app.get("/fault")
    async def fault():
        raise RuntimeError("private failure")

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/fault", headers={"X-Request-Id": "failure-1"})

    output = capsys.readouterr().out
    event = json.loads(output)
    assert response.status_code == 500
    assert response.headers["X-Request-Id"] == response.json()["request_id"] == event["request_id"] == "failure-1"
    assert (event["event"], event["level"], event["status"]) == ("request_failed", "error", 500)
    assert "private failure" not in output


@pytest.mark.parametrize("port", [0, -1, 65536, "abc"])
def test_invalid_port(port):
    with pytest.raises(ValidationError):
        Settings(port=port)
