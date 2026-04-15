from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from backend_app.settings import Settings


CheckpointBackendName = Literal["sqlite", "redis", "none"]


@dataclass(frozen=True)
class CheckpointerHandle:
    backend: CheckpointBackendName
    checkpointer: Any


def resolve_checkpoint_backend(settings: Settings) -> CheckpointBackendName:
    raw = (settings.agent_checkpoint_backend or "").strip().lower()
    if raw in {"sqlite", "redis", "none"}:
        return raw  # type: ignore[return-value]
    return "sqlite"


def build_checkpointer(settings: Settings) -> CheckpointerHandle:
    backend = resolve_checkpoint_backend(settings)
    if backend == "none":
        return CheckpointerHandle(backend="none", checkpointer=None)

    if backend == "sqlite":
        from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore[import-not-found]

        path = (settings.agent_sqlite_checkpoint_path or "").strip()
        if not path:
            path = "workspace/agent_checkpoints.sqlite3"
        return CheckpointerHandle(backend="sqlite", checkpointer=SqliteSaver.from_conn_string(path))

    from langgraph.checkpoint.redis import RedisSaver  # type: ignore[import-not-found]

    redis_url = (settings.agent_redis_checkpoint_url or "").strip() or settings.redis_url
    return CheckpointerHandle(backend="redis", checkpointer=RedisSaver.from_conn_string(redis_url))


__all__ = [
    "CheckpointBackendName",
    "CheckpointerHandle",
    "build_checkpointer",
    "resolve_checkpoint_backend",
]

