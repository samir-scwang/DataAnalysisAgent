from __future__ import annotations

from typing import Final

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from backend_app.settings import Settings

from .store_backend import NamespacedStore, StoreBackend, build_tenant_namespace

_DEV_SHARED_STORE: BaseStore | None = None
_DEFAULT_ROOT_NAMESPACE: Final[tuple[str, ...]] = ("memories",)


def build_default_store(settings: Settings) -> BaseStore:
    """
    Development-default store factory.

    Today this uses an in-memory store (no extra deps, stable imports).
    Tenant isolation is enforced by `NamespacedStore` via namespace prefixing.
    """

    # Settings is kept for future backend selection without changing call sites.
    _ = settings
    global _DEV_SHARED_STORE
    if _DEV_SHARED_STORE is None:
        _DEV_SHARED_STORE = InMemoryStore()
    return _DEV_SHARED_STORE


def build_store_backend(*, settings: Settings, user_id: str, workspace_id: str) -> StoreBackend:
    base = build_default_store(settings)
    tenant_ns = build_tenant_namespace(user_id=user_id, workspace_id=workspace_id)
    # Keep a stable top-level prefix so all agent memories live under /memories/<user>/<workspace>/...
    namespaced = NamespacedStore(base, namespace_prefix=_DEFAULT_ROOT_NAMESPACE + tenant_ns)
    return StoreBackend(store=namespaced, namespace=tenant_ns)

