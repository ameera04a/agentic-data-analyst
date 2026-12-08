from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from agentic_data_analyst import api, rate_limit
from agentic_data_analyst.config import settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        settings,
        "jwt_secret",
        SecretStr("long-dummy-signing-key-used-only-for-offline-unit-tests"),
    )
    with TestClient(api.app) as client:
        yield client


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/users/me"),
        ("get", "/analyses"),
        ("get", f"/analyses/{uuid4()}"),
        ("post", "/analyses"),
        ("patch", f"/analyses/{uuid4()}"),
        ("delete", f"/analyses/{uuid4()}"),
    ],
)
def test_requires_authentication(client, method, path):
    assert client.request(method, path).status_code == 401


@pytest.mark.parametrize(
    "kind", ["expired", "wrong-key", "wrong-alg", "missing-exp", "malformed"]
)
def test_invalid_tokens(client, kind):
    payload = {"sub": str(uuid4()), "exp": 1 if kind == "expired" else 4102444800}
    if kind == "missing-exp":
        del payload["exp"]
    key = (
        "incorrect-test-key-123456789012345678901"
        if kind == "wrong-key"
        else settings.jwt_secret.get_secret_value()
    )
    token = jwt.encode(
        payload, key, algorithm="HS384" if kind == "wrong-alg" else "HS256"
    )
    if kind == "malformed":
        token = "malformed"
    assert (
        client.get(
            "/users/me", headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 401
    )


def test_redis_outage_fails_closed(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RedisConnectionError("private diagnostic")

    monkeypatch.setattr(rate_limit, "consume", unavailable)
    response = client.post(
        "/auth/login", json={"email": "u@example.com", "password": "password"}
    )
    assert response.status_code == 503
    assert "private" not in response.text


def test_database_outage_preserves_liveness(client, monkeypatch):
    def unavailable():
        raise OperationalError(None, None, RuntimeError("private diagnostic"))

    monkeypatch.setattr(api, "SessionLocal", unavailable)
    assert client.get("/health/live").status_code == 200
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert "private" not in response.text
    assert response.headers["X-Request-ID"]


def test_invalid_registration_redacted(client, monkeypatch):
    monkeypatch.setattr(rate_limit, "consume", lambda **kw: -1)
    response = client.post(
        "/auth/register", json={"email": "oops", "password": "sensitive"}
    )
    assert response.status_code == 422
    assert "sensitive" not in response.text


def test_internal_error_redaction_and_cors(client, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("sensitive diagnostic")

    monkeypatch.setattr(rate_limit, "consume", broken)
    request_id = str(uuid4())
    response = client.post(
        "/auth/login",
        json={"email": "u@example.com", "password": "password"},
        headers={"X-Request-ID": request_id, "Origin": "http://localhost:5173"},
    )
    assert response.status_code == 500
    assert "sensitive" not in response.text
    assert response.headers["X-Request-ID"] == request_id
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
