from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .store_factory import build_store_backend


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

    workspace_root = Path(ctx.workspace_root).resolve()

    # Default: ephemeral state (requires LangGraph execution context at call time).
    default = StateBackend()

    # /workspace/: map virtual paths to the request workspace root.
    workspace_backend = FilesystemBackend(root_dir=workspace_root, virtual_mode=True)

    store_handle = build_store_backend(
        settings=ctx.settings,
        user_id=ctx.user_id,
        workspace_id=ctx.workspace_id,
    )
    store_backend = StoreBackend(
        store=store_handle.store,
        namespace=lambda _rt, ns=store_handle.namespace: ns,
    )

    return CompositeBackend(
        default=default,
        routes={
            "/workspace/": workspace_backend,
            "/memories/": store_backend,
        },
        artifacts_root="/",
    )

