from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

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
        # Lazy import so module import stays stable even if optional deps evolve.
        from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore[import-not-found]

        path = (settings.agent_sqlite_checkpoint_path or "").strip()
        if not path:
            path = "workspace/agent_checkpoints.sqlite3"
        return CheckpointerHandle(backend="sqlite", checkpointer=SqliteSaver.from_conn_string(path))

    # backend == "redis"
    from langgraph.checkpoint.redis import RedisSaver  # type: ignore[import-not-found]

    redis_url = (settings.agent_redis_checkpoint_url or "").strip() or settings.redis_url
    return CheckpointerHandle(backend="redis", checkpointer=RedisSaver.from_conn_string(redis_url))


class CompositeBackendContext(Protocol):
    workspace_root: Path
    thread_id: str


def build_composite_backend(ctx: CompositeBackendContext):
    """
    Build a Deep Agents composite backend with virtual path routing.

    Routing rules:
    - default: StateBackend (ephemeral, per-thread, LangGraph state)
    - /workspace/: FilesystemBackend rooted at current request workspace
    - /memories/: StoreBackend (LangGraph BaseStore)
    """
    from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend, StoreBackend
    from langgraph.store.memory import InMemoryStore

    workspace_root = Path(ctx.workspace_root).resolve()

    # Default: ephemeral state (requires LangGraph execution context at call time).
    default = StateBackend()

    # /workspace/: map virtual paths to the request workspace root.
    workspace_backend = FilesystemBackend(root_dir=workspace_root, virtual_mode=True)

    # /memories/: store-backed virtual filesystem. For now, provide an explicit
    # in-memory store plus per-thread namespace so this backend is usable in unit
    # tests and outside a LangGraph execution context.
    # LangGraph store namespace labels cannot contain periods, so we avoid using
    # the full thread_id namespace string directly.
    thread_label = str(ctx.thread_id).split(":")[-1].replace(".", "_")
    store_backend = StoreBackend(
        store=InMemoryStore(),
        namespace=lambda _rt: ("memories", thread_label),
    )

    return CompositeBackend(
        default=default,
        routes={
            "/workspace/": workspace_backend,
            "/memories/": store_backend,
        },
        artifacts_root="/",
    )

