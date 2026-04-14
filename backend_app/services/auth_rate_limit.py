from __future__ import annotations

from typing import Protocol

from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from ..auth.exceptions import AuthAPIError
from ..settings import settings


class RateLimitClient(Protocol):
    async def incr(self, key: str) -> int: ...

    async def expire(self, key: str, seconds: int) -> None: ...

    async def aclose(self) -> None: ...


_redis_client: RateLimitClient | None = None


def _redis() -> RateLimitClient:
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


async def close_auth_rate_limit_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


def set_rate_limit_client_for_tests(client: RateLimitClient | None) -> None:
    global _redis_client
    _redis_client = client


def _client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "").strip()
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _key(*parts: str) -> str:
    prefix = settings.redis_prefix.rstrip(":")
    return ":".join([prefix, "auth", "ratelimit", *parts])


async def _enforce_limit(key: str, *, limit: int, window_sec: int) -> None:
    try:
        current = await _redis().incr(key)
        if current == 1:
            await _redis().expire(key, window_sec)
        if current > limit:
            raise AuthAPIError(
                status_code=429,
                code="too_many_requests",
                message="Too many authentication attempts. Please try again later.",
            )
    except RedisError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc


async def enforce_register_rate_limit(request: Request) -> None:
    ip = _client_ip(request)
    await _enforce_limit(
        _key("register", ip),
        limit=settings.auth_register_rate_limit_count,
        window_sec=settings.auth_register_rate_limit_window_sec,
    )


async def enforce_login_rate_limit(request: Request, login: str) -> None:
    ip = _client_ip(request)
    normalized_login = login.strip().lower()
    await _enforce_limit(
        _key("login", ip, normalized_login),
        limit=settings.auth_login_rate_limit_count,
        window_sec=settings.auth_login_rate_limit_window_sec,
    )
