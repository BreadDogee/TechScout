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


@pytest.mark.parametrize("port", [0, -1, 65536, "abc"])
def test_invalid_port(port):
    with pytest.raises(ValidationError):
        Settings(port=port)
