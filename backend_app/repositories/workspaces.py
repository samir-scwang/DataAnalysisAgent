from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.workspace import Workspace
from ..settings import settings


def slugify_workspace_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", (name or "").strip().lower())
    cleaned = cleaned.strip("-_")
    return cleaned or "workspace"


def build_workspace_root_relpath(user_id: str, workspace_id: str) -> str:
    return Path(workspace_id)


def build_workspace_env_relpath(root_relpath: str) -> str:
    return Path(root_relpath) / ".sandbox" / "venv"


async def list_workspaces_for_user(session: AsyncSession, user_id: str) -> list[Workspace]:
    result = await session.execute(
        select(Workspace)
        .where(Workspace.user_id == user_id)
        .order_by(Workspace.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_workspace_for_user(
    session: AsyncSession, workspace_id: str, user_id: str
) -> Workspace | None:
    result = await session.execute(
        select(Workspace).where(
            Workspace.workspace_id == workspace_id,
            Workspace.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def get_workspace_by_legacy_session_id(
    session: AsyncSession, legacy_session_id: str, user_id: str
) -> Workspace | None:
    result = await session.execute(
        select(Workspace).where(
            Workspace.legacy_session_id == legacy_session_id,
            Workspace.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def create_workspace(
    session: AsyncSession,
    *,
    user_id: str,
    name: str,
    legacy_session_id: str | None = None,
) -> Workspace:
    temp_id = Workspace.workspace_id.default.arg()  # type: ignore[attr-defined]
    root_relpath = build_workspace_root_relpath(user_id, temp_id).as_posix()
    workspace = Workspace(
        workspace_id=temp_id,
        user_id=user_id,
        name=(name or "").strip() or "Workspace",
        slug=slugify_workspace_name(name),
        status="active",
        root_relpath=root_relpath,
        sandbox_env_relpath=build_workspace_env_relpath(root_relpath).as_posix(),
        legacy_session_id=legacy_session_id,
    )
    session.add(workspace)
    await session.commit()
    await session.refresh(workspace)
    workspace_root = Path(settings.workspace_base_dir).resolve() / workspace.root_relpath
    workspace_root.mkdir(parents=True, exist_ok=True)
    (workspace_root / "generated").mkdir(parents=True, exist_ok=True)
    return workspace


async def rename_workspace(
    session: AsyncSession, workspace: Workspace, name: str
) -> Workspace:
    workspace.name = (name or "").strip() or workspace.name
    workspace.slug = slugify_workspace_name(workspace.name)
    await session.commit()
    await session.refresh(workspace)
    return workspace
