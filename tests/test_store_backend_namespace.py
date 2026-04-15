from __future__ import annotations

import pytest
from langgraph.store.memory import InMemoryStore

from backend_app.agent.store_backend import NamespacedStore, build_tenant_namespace


def test_build_tenant_namespace_requires_user_and_workspace() -> None:
    with pytest.raises(ValueError):
        build_tenant_namespace(user_id="", workspace_id="w-1")

    with pytest.raises(ValueError):
        build_tenant_namespace(user_id="u-1", workspace_id="")


def test_namespaced_store_isolates_same_key_across_tenants() -> None:
    inner = InMemoryStore()
    tenant_a = NamespacedStore(inner, namespace_prefix=("memories", "u-1", "w-1"))
    tenant_b = NamespacedStore(inner, namespace_prefix=("memories", "u-2", "w-2"))

    tenant_a.put(("notes",), "shared-key", {"value": "tenant-a"})
    tenant_b.put(("notes",), "shared-key", {"value": "tenant-b"})

    result_a = tenant_a.get(("notes",), "shared-key")
    result_b = tenant_b.get(("notes",), "shared-key")

    assert result_a is not None
    assert result_b is not None
    assert result_a.value == {"value": "tenant-a"}
    assert result_b.value == {"value": "tenant-b"}


def test_namespaced_store_list_namespaces_stays_within_prefix() -> None:
    inner = InMemoryStore()
    tenant_a = NamespacedStore(inner, namespace_prefix=("memories", "u-1", "w-1"))
    tenant_b = NamespacedStore(inner, namespace_prefix=("memories", "u-2", "w-2"))

    tenant_a.put(("notes",), "a", {"value": 1})
    tenant_b.put(("notes",), "b", {"value": 2})

    namespaces_a = tenant_a.list_namespaces()
    namespaces_b = tenant_b.list_namespaces()

    assert ("memories", "u-1", "w-1", "notes") in namespaces_a
    assert ("memories", "u-2", "w-2", "notes") not in namespaces_a
    assert ("memories", "u-2", "w-2", "notes") in namespaces_b
    assert ("memories", "u-1", "w-1", "notes") not in namespaces_b
