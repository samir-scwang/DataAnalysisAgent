from __future__ import annotations

from pathlib import Path

from backend_app.agent.checkpoints import build_checkpointer, resolve_checkpoint_backend
from backend_app.settings import settings


def test_resolve_checkpoint_backend_normalizes_unknown_to_sqlite() -> None:
    object.__setattr__(settings, "agent_checkpoint_backend", "unknown")
    assert resolve_checkpoint_backend(settings) == "sqlite"


def test_build_checkpointer_none_backend_returns_empty_handle() -> None:
    object.__setattr__(settings, "agent_checkpoint_backend", "none")
    handle = build_checkpointer(settings)
    assert handle.backend == "none"
    assert handle.checkpointer is None


def test_build_checkpointer_sqlite_uses_configured_path(tmp_path: Path) -> None:
    object.__setattr__(settings, "agent_checkpoint_backend", "sqlite")
    object.__setattr__(
        settings,
        "agent_sqlite_checkpoint_path",
        str((tmp_path / "agent_checkpoints.sqlite3").resolve()),
    )
    handle = build_checkpointer(settings)
    assert handle.backend == "sqlite"
    assert handle.checkpointer is not None
