from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, cast

from langgraph.store.base import (
    BaseStore,
    GetOp,
    ListNamespacesOp,
    MatchCondition,
    Op,
    PutOp,
    Result,
    SearchOp,
)


def build_tenant_namespace(*, user_id: str, workspace_id: str) -> tuple[str, str]:
    user = str(user_id or "").strip()
    workspace = str(workspace_id or "").strip()
    if not user or not workspace:
        raise ValueError("user_id and workspace_id are required for store namespace isolation")
    return (user, workspace)


@dataclass(frozen=True)
class StoreBackend:
    """
    A thin adapter that binds a tenant-isolated namespace to a LangGraph store.

    The namespace MUST include at least (user_id, workspace_id) so that different
    tenants never observe each other's /memories/ content even when they share
    the same underlying store instance.
    """

    store: BaseStore
    namespace: tuple[str, ...]


class NamespacedStore(BaseStore):
    """
    Prefix all store operations with a fixed namespace.

    This is the enforcement point for multi-tenant isolation when multiple
    sessions/users share a single underlying store instance.
    """

    def __init__(self, inner: BaseStore, *, namespace_prefix: tuple[str, ...]):
        self._inner = inner
        self._prefix = tuple(str(p).strip() for p in namespace_prefix if str(p).strip())
        if not self._prefix:
            raise ValueError("namespace_prefix must be non-empty")

    @property
    def inner(self) -> BaseStore:
        return self._inner

    @property
    def namespace_prefix(self) -> tuple[str, ...]:
        return self._prefix

    def batch(self, ops: Iterable[Op]) -> list[Result]:
        return cast(list[Result], self._inner.batch(self._with_prefix(ops)))

    async def abatch(self, ops: Iterable[Op]) -> list[Result]:
        return cast(list[Result], await self._inner.abatch(self._with_prefix(ops)))

    def _with_prefix(self, ops: Iterable[Op]) -> list[Op]:
        prefixed: list[Op] = []
        for op in ops:
            if isinstance(op, GetOp):
                prefixed.append(GetOp(self._prefix + tuple(op.namespace), op.key, op.refresh_ttl))
                continue
            if isinstance(op, PutOp):
                prefixed.append(
                    PutOp(
                        self._prefix + tuple(op.namespace),
                        op.key,
                        op.value,
                        op.index,
                        op.ttl,
                    )
                )
                continue
            if isinstance(op, SearchOp):
                prefixed.append(
                    SearchOp(
                        self._prefix + tuple(op.namespace_prefix),
                        op.filter,
                        op.limit,
                        op.offset,
                        op.query,
                        op.refresh_ttl,
                    )
                )
                continue
            if isinstance(op, ListNamespacesOp):
                conditions: list[MatchCondition] = []
                has_prefix = False
                for cond in op.match_conditions or ():
                    if cond.match_type == "prefix":
                        has_prefix = True
                        conditions.append(MatchCondition("prefix", self._prefix + tuple(cond.path)))
                    else:
                        conditions.append(cond)
                if not has_prefix:
                    conditions.insert(0, MatchCondition("prefix", self._prefix))
                prefixed.append(ListNamespacesOp(tuple(conditions), op.max_depth, op.limit, op.offset))
                continue

            # Fall back to delegating unmodified if LangGraph adds new ops.
            prefixed.append(op)
        return prefixed

