from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from deepagents.backends import CompositeBackend
from deepagents.backends.protocol import LsResult, WriteResult

from backend_app.agent.backends import build_composite_backend
from backend_app.agent.store_factory import build_store_backend
from backend_app.models.session_meta import SessionMeta
from backend_app.models.workspace import Workspace
from backend_app.services.runtime_context import build_runtime_context
from backend_app.settings import settings


def _build_ctx(tmp_path: Path):
    object.__setattr__(settings, "workspace_base_dir", str(tmp_path / "workspace-base"))

    workspace = Workspace(
        workspace_id="w-123",
        user_id="u-123",
        name="Demo",
        slug="demo",
        root_relpath="u-123/demo",
        sandbox_env_relpath="u-123/demo/.env",
        legacy_session_id=None,
    )
    meta = SessionMeta(
        session_id="s-123",
        workspace_id="w-123",
        user_id="u-123",
        title="Session",
        status="active",
    )
    return build_runtime_context(workspace=workspace, session_meta=meta, runtime_payload={"provider": "local"})


def test_build_composite_backend_routes_workspace_to_request_root(tmp_path: Path):
    ctx = _build_ctx(tmp_path)
    backend = build_composite_backend(ctx)

    backend.write("/workspace/hello.txt", "hi workspace")
    target = ctx.workspace_root / "hello.txt"
    assert target.exists()
    assert target.read_text(encoding="utf-8") == "hi workspace"


def test_build_composite_backend_routes_memories_to_store_not_workspace(tmp_path: Path):
    ctx = _build_ctx(tmp_path)
    backend = build_composite_backend(ctx)

    backend.write("/memories/note.txt", "hi memories")
    assert not (ctx.workspace_root / "note.txt").exists()

    read = backend.read("/memories/note.txt")
    assert read.error is None
    assert read.file_data is not None
    assert read.file_data["content"] == "hi memories"

    listed = backend.ls("/memories/")
    assert listed.error is None
    paths = [e["path"] for e in (listed.entries or [])]
    assert "/memories/note.txt" in paths


def test_build_composite_backend_uses_tenant_scoped_store_namespace(tmp_path: Path):
    ctx = _build_ctx(tmp_path)
    backend = build_composite_backend(ctx)

    backend.write("/memories/shared.txt", "tenant-a")

    other_workspace = Workspace(
        workspace_id="w-456",
        user_id="u-123",
        name="Other",
        slug="other",
        root_relpath="u-123/other",
        sandbox_env_relpath="u-123/other/.env",
        legacy_session_id=None,
    )
    other_meta = SessionMeta(
        session_id="s-456",
        workspace_id="w-456",
        user_id="u-123",
        title="Other Session",
        status="active",
    )
    other_ctx = build_runtime_context(
        workspace=other_workspace,
        session_meta=other_meta,
        runtime_payload={"provider": "local"},
    )
    other_backend = build_composite_backend(other_ctx)

    read = other_backend.read("/memories/shared.txt")
    assert read.file_data is None

    store_a = build_store_backend(settings=ctx.settings, user_id=ctx.user_id, workspace_id=ctx.workspace_id)
    store_b = build_store_backend(
        settings=other_ctx.settings,
        user_id=other_ctx.user_id,
        workspace_id=other_ctx.workspace_id,
    )
    assert store_a.namespace != store_b.namespace


@dataclass
class _RecordingBackend:
    name: str
    writes: list[tuple[str, str]]

    def ls(self, path: str) -> LsResult:
        return LsResult(entries=[])

    def write(self, file_path: str, content: str) -> WriteResult:
        self.writes.append((file_path, content))
        return WriteResult()


def test_composite_backend_longest_prefix_route_wins():
    default = _RecordingBackend(name="default", writes=[])
    a = _RecordingBackend(name="a", writes=[])
    b = _RecordingBackend(name="b", writes=[])

    composite = CompositeBackend(
        default=default,
        routes={
            "/memories/": a,
            "/memories/special/": b,
        },
    )

    composite.write("/memories/special/x.txt", "1")
    assert b.writes == [("/x.txt", "1")]
    assert a.writes == []
    assert default.writes == []


def test_composite_backend_ls_root_aggregates_virtual_dirs():
    default = _RecordingBackend(name="default", writes=[])

    composite = CompositeBackend(
        default=default,
        routes={
            "/workspace/": _RecordingBackend(name="ws", writes=[]),
            "/memories/": _RecordingBackend(name="mem", writes=[]),
        },
    )

    listed = composite.ls("/")
    assert listed.error is None
    paths = [e["path"] for e in (listed.entries or [])]
    assert "/workspace/" in paths
    assert "/memories/" in paths

