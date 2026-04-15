from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from .auth.exceptions import AuthAPIError
from .settings import settings


class AuthBackendUnavailableError(RuntimeError):
    pass


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_current_database_url: str | None = None


def _build_engine(database_url: str) -> AsyncEngine:
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if database_url.startswith("sqlite+"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_async_engine(database_url, **kwargs)


def get_database_url() -> str:
    database_url = settings.mysql_url.strip()
    if not database_url:
        raise AuthBackendUnavailableError("Authentication database is not configured")
    return database_url


def get_engine() -> AsyncEngine:
    global _engine, _session_factory, _current_database_url
    database_url = get_database_url()
    if _engine is None or _session_factory is None or _current_database_url != database_url:
        _engine = _build_engine(database_url)
        _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
        _current_database_url = database_url
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        get_engine()
    if _session_factory is None:
        raise AuthBackendUnavailableError("Authentication database is not available")
    return _session_factory


async def get_db_session() -> AsyncIterator[AsyncSession]:
    try:
        session_factory = get_session_factory()
    except AuthBackendUnavailableError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc
    async with session_factory() as session:
        yield session


async def init_models() -> None:
    from .models import command_event as _command_event  # noqa: F401
    from .models import session_meta as _session_meta  # noqa: F401
    from .models import session_state_snapshot as _session_state_snapshot  # noqa: F401
    from .models import user as _user  # noqa: F401
    from .models import workspace as _workspace  # noqa: F401

    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def close_database() -> None:
    global _engine, _session_factory, _current_database_url
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None
    _current_database_url = None


async def reset_database_for_tests() -> None:
    await close_database()
