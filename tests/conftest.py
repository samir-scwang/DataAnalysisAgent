"""Shared test hooks — reset global Redis client so ASGI lifespan shutdown ordering cannot strand state."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
async def _reset_global_redis_between_tests() -> None:
    from backend_app.services import session_store

    await session_store.close_redis()
    yield
    await session_store.close_redis()
