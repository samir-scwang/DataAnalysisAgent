from __future__ import annotations

from pathlib import Path

import pytest

from backend_app.models.session_meta import SessionMeta
from backend_app.models.workspace import Workspace
from backend_app.services.runtime_context import build_runtime_context, build_thread_id
from backend_app.settings import settings


def test_thread_id_is_stable_for_same_triple():
    a = build_thread_id(user_id="u1", workspace_id="w1", session_id="s1")
    b = build_thread_id(user_id="u1", workspace_id="w1", session_id="s1")
    assert a == b


@pytest.mark.parametrize(
    "kwargs_a,kwargs_b",
    [
        ({"user_id": "u1", "workspace_id": "w1", "session_id": "s1"}, {"user_id": "u2", "workspace_id": "w1", "session_id": "s1"}),
        ({"user_id": "u1", "workspace_id": "w1", "session_id": "s1"}, {"user_id": "u1", "workspace_id": "w2", "session_id": "s1"}),
        ({"user_id": "u1", "workspace_id": "w1", "session_id": "s1"}, {"user_id": "u1", "workspace_id": "w1", "session_id": "s2"}),
    ],
)
def test_thread_id_does_not_collide_across_user_workspace_or_session(kwargs_a, kwargs_b):
    a = build_thread_id(**kwargs_a)
    b = build_thread_id(**kwargs_b)
    assert a != b


def test_runtime_context_thread_id_aligns_with_session_workspace_user(tmp_path: Path):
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

    ctx = build_runtime_context(workspace=workspace, session_meta=meta, runtime_payload={"provider": "local"})
    assert ctx.thread_tuple == ("u-123", "w-123", "s-123")
    assert ctx.thread_id == build_thread_id(user_id="u-123", workspace_id="w-123", session_id="s-123")
    assert ctx.workspace_root.is_absolute()
    assert ctx.workspace_root.exists()
    assert ctx.workspace_root == (Path(settings.workspace_base_dir).resolve() / "u-123/demo").resolve()
    assert ctx.settings is settings

