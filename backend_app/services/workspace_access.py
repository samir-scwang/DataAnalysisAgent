from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.session_meta import SessionMeta
from ..models.workspace import Workspace
from ..repositories.sessions import get_session_by_id_for_user, get_session_for_workspace
from ..repositories.workspaces import get_workspace_for_user
from ..settings import settings


async def require_workspace_for_user(
    session: AsyncSession, *, workspace_id: str, user_id: str
) -> Workspace:
    workspace = await get_workspace_for_user(session, workspace_id, user_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


async def require_session_for_workspace(
    session: AsyncSession, *, session_id: str, workspace_id: str, user_id: str
) -> SessionMeta:
    meta = await get_session_for_workspace(session, session_id, workspace_id, user_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return meta


async def resolve_workspace_and_session(
    session: AsyncSession,
    *,
    workspace_id: str | None,
    session_id: str,
    user_id: str,
) -> tuple[Workspace, SessionMeta]:
    if workspace_id:
        workspace = await require_workspace_for_user(session, workspace_id=workspace_id, user_id=user_id)
        meta = await require_session_for_workspace(
            session, session_id=session_id, workspace_id=workspace.workspace_id, user_id=user_id
        )
        return workspace, meta

    meta = await get_session_by_id_for_user(session, session_id, user_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Session not found")
    workspace = await require_workspace_for_user(session, workspace_id=meta.workspace_id, user_id=user_id)
    return workspace, meta


def resolve_workspace_root(workspace: Workspace) -> Path:
    root = (Path(settings.workspace_base_dir).resolve() / workspace.root_relpath).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_workspace_env_path(workspace: Workspace) -> Path:
    """Shared project venv interpreter (workspace row is ignored)."""
    from .sandbox_env import resolve_shared_venv_python

    _ = workspace
    return resolve_shared_venv_python()
