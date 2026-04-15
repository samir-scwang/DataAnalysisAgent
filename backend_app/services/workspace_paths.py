from __future__ import annotations

from pathlib import Path

from ..settings import settings
from .workspace import get_session_workspace

WORKSPACE_DATA_DIR = "workspace_data"


def owned_workspace_relpath(user_id: str, workspace_id: str) -> str:
    return (Path(WORKSPACE_DATA_DIR) / user_id / workspace_id).as_posix()


def owned_workspace_root(user_id: str, workspace_id: str) -> Path:
    return (Path(settings.workspace_base_dir).resolve() / WORKSPACE_DATA_DIR / user_id / workspace_id).resolve()


def legacy_session_root(session_id: str) -> Path:
    return Path(get_session_workspace(session_id)).resolve()


def flat_workspace_fallback_root(workspace_id: str) -> Path:
    """Pre–layout-migration workspaces may live directly under base/{workspace_id}."""
    return (Path(settings.workspace_base_dir).resolve() / workspace_id).resolve()


def ensure_workspace_layout(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "generated").mkdir(parents=True, exist_ok=True)
    (root / "files").mkdir(parents=True, exist_ok=True)


def resolve_workspace_dir_for_writes(
    session_id: str,
    workspace_id: str | None,
    user_id: str | None,
) -> str:
    """New writes: owned path when workspace_id + user_id; else legacy session directory."""
    if workspace_id and user_id:
        root = owned_workspace_root(user_id, workspace_id)
        ensure_workspace_layout(root)
        return str(root)
    root = legacy_session_root(session_id)
    ensure_workspace_layout(root)
    return str(root)


def resolve_workspace_dir_for_reads(
    session_id: str,
    workspace_id: str | None,
    user_id: str | None,
) -> str:
    """Dual-read: prefer PRD layout, then flat uuid dir, then legacy session-only path."""
    if workspace_id and user_id:
        primary = owned_workspace_root(user_id, workspace_id)
        if primary.exists():
            return str(primary)
    if workspace_id:
        flat = flat_workspace_fallback_root(workspace_id)
        if flat.exists():
            return str(flat)
    return str(legacy_session_root(session_id))
