from __future__ import annotations

import time
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError

from backend_app.app import create_app
from backend_app.db import init_models, reset_database_for_tests
from backend_app.services import auth_rate_limit, session_store
from backend_app.settings import settings


class MemoryRateLimitClient:
    def __init__(self) -> None:
        self._values: dict[str, tuple[int, float | None]] = {}

    async def incr(self, key: str) -> int:
        value, expiry = self._values.get(key, (0, None))
        if expiry is not None and expiry <= time.time():
            value = 0
            expiry = None
        value += 1
        self._values[key] = (value, expiry)
        return value

    async def expire(self, key: str, seconds: int) -> None:
        value, _ = self._values.get(key, (0, None))
        self._values[key] = (value, time.time() + seconds)

    async def aclose(self) -> None:
        return None


@pytest.fixture()
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "auth-test.sqlite3"
    object.__setattr__(settings, "mysql_url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    object.__setattr__(settings, "jwt_secret", "x" * 48)
    object.__setattr__(settings, "jwt_issuer", "deepanalyze-test")
    object.__setattr__(settings, "cors_origins", ["http://localhost:4000"])
    object.__setattr__(settings, "auth_register_rate_limit_count", 2)
    object.__setattr__(settings, "auth_register_rate_limit_window_sec", 60)
    object.__setattr__(settings, "auth_login_rate_limit_count", 2)
    object.__setattr__(settings, "auth_login_rate_limit_window_sec", 60)

    await reset_database_for_tests()
    await init_models()
    auth_rate_limit.set_rate_limit_client_for_tests(MemoryRateLimitClient())

    async def _fake_list_sessions():
        return []

    monkeypatch.setattr(session_store, "list_sessions", _fake_list_sessions)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    auth_rate_limit.set_rate_limit_client_for_tests(None)
    await reset_database_for_tests()


@pytest.mark.asyncio
async def test_register_login_and_me_flow(client: AsyncClient):
    register_response = await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.0.1"},
        json={
            "username": "Alice_01",
            "email": "Alice@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert register_response.status_code == 201, register_response.text
    register_payload = register_response.json()
    assert register_payload["user"]["email"] == "alice@example.com"
    assert register_payload["user"]["user_id"]
    assert register_payload["token_type"] == "bearer"

    login_response = await client.post(
        "/v1/auth/login",
        headers={"x-forwarded-for": "10.0.0.2"},
        json={
            "login": "alice@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert login_response.status_code == 200, login_response.text
    token = login_response.json()["access_token"]

    me_response = await client.get(
        "/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_response.status_code == 200, me_response.text
    me_payload = me_response.json()
    assert me_payload["user"]["username"] == "Alice_01"


@pytest.mark.asyncio
async def test_duplicate_registration_returns_conflict(client: AsyncClient):
    payload = {
        "username": "Bob_01",
        "email": "bob@example.com",
        "password": "correct horse battery staple",
    }
    first = await client.post("/v1/auth/register", headers={"x-forwarded-for": "10.0.1.1"}, json=payload)
    second = await client.post("/v1/auth/register", headers={"x-forwarded-for": "10.0.1.2"}, json=payload)
    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text
    assert second.json()["error"]["code"] in {"username_taken", "email_taken"}


@pytest.mark.asyncio
async def test_login_throttle_and_invalid_token(client: AsyncClient):
    await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.2.1"},
        json={
            "username": "Carol_01",
            "email": "carol@example.com",
            "password": "correct horse battery staple",
        },
    )

    for _ in range(2):
        response = await client.post(
            "/v1/auth/login",
            headers={"x-forwarded-for": "10.0.2.2"},
            json={"login": "carol@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 401, response.text

    throttled = await client.post(
        "/v1/auth/login",
        headers={"x-forwarded-for": "10.0.2.2"},
        json={"login": "carol@example.com", "password": "wrong-password"},
    )
    assert throttled.status_code == 429, throttled.text
    assert throttled.json()["error"]["code"] == "too_many_requests"

    invalid_me = await client.get(
        "/v1/auth/me",
        headers={"Authorization": "Bearer invalid.token.value"},
    )
    assert invalid_me.status_code == 401, invalid_me.text
    assert invalid_me.json()["error"]["code"] == "token_invalid"


@pytest.mark.asyncio
async def test_auth_backend_unavailable_returns_503(client: AsyncClient):
    object.__setattr__(settings, "mysql_url", "")
    await reset_database_for_tests()

    auth_response = await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.3.1"},
        json={
            "username": "Dana_01",
            "email": "dana@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert auth_response.status_code == 503, auth_response.text
    assert auth_response.json()["error"]["code"] == "auth_backend_unavailable"


@pytest.mark.asyncio
async def test_password_whitespace_is_preserved(client: AsyncClient):
    password = "  padded-secret  "
    register_response = await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.4.1"},
        json={
            "username": "Eve_01",
            "email": "eve@example.com",
            "password": password,
        },
    )
    assert register_response.status_code == 201, register_response.text

    good_login = await client.post(
        "/v1/auth/login",
        headers={"x-forwarded-for": "10.0.4.2"},
        json={"login": "eve@example.com", "password": password},
    )
    assert good_login.status_code == 200, good_login.text

    bad_login = await client.post(
        "/v1/auth/login",
        headers={"x-forwarded-for": "10.0.4.3"},
        json={"login": "eve@example.com", "password": password.strip()},
    )
    assert bad_login.status_code == 401, bad_login.text
    assert bad_login.json()["error"]["code"] == "invalid_credentials"


@pytest.mark.asyncio
async def test_rate_limit_backend_failure_returns_503(client: AsyncClient):
    class BrokenRateLimitClient:
        async def incr(self, key: str) -> int:
            raise RedisError("redis unavailable")

        async def expire(self, key: str, seconds: int) -> None:
            return None

        async def aclose(self) -> None:
            return None

    auth_rate_limit.set_rate_limit_client_for_tests(BrokenRateLimitClient())

    response = await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.5.1"},
        json={
            "username": "Frank_01",
            "email": "frank@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "auth_backend_unavailable"

    auth_rate_limit.set_rate_limit_client_for_tests(MemoryRateLimitClient())
