from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..repositories.sessions import create_session_meta_with_id, get_session_by_id_for_user
from ..repositories.workspaces import create_workspace, get_workspace_by_legacy_session_id
from ..services import session_store
from ..services.workspace_paths import legacy_session_root
from ..settings import settings


def _copy_legacy_tree_into_workspace(*, src_root: Path, dest_root: Path) -> None:
    if not src_root.exists():
        return
    dest_root.mkdir(parents=True, exist_ok=True)
    for path in src_root.rglob("*"):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(src_root)
        except ValueError:
            continue
        target = dest_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


async def adopt_legacy_session_for_user(
    db_session: AsyncSession,
    *,
    user_id: str,
    legacy_session_id: str,
    workspace_name: str = "",
) -> dict[str, Any]:
    legacy_session_id = (legacy_session_id or "").strip()
    if not legacy_session_id:
        raise HTTPException(status_code=400, detail="legacy_session_id is required")

    if await get_session_by_id_for_user(db_session, legacy_session_id, user_id) is not None:
        raise HTTPException(
            status_code=409,
            detail="This session is already linked to a workspace for your account",
        )

    if await get_workspace_by_legacy_session_id(db_session, legacy_session_id, user_id) is not None:
        raise HTTPException(
            status_code=409,
            detail="This legacy session was already imported",
        )

    detail = await session_store.get_session_detail(legacy_session_id)
    src_root = legacy_session_root(legacy_session_id)
    has_disk = src_root.exists() and any(src_root.iterdir())
    if detail is None and not has_disk:
        raise HTTPException(status_code=404, detail="Legacy session not found")

    session_title = "Imported Session"
    if detail and detail.get("session"):
        session_title = str(detail["session"].get("name") or session_title).strip() or session_title

    base_name = (workspace_name or "").strip() or f"{session_title} workspace ({legacy_session_id[-12:]})"

    try:
        workspace = await create_workspace(
            db_session,
            user_id=user_id,
            name=base_name,
            legacy_session_id=legacy_session_id,
        )
    except IntegrityError:
        await db_session.rollback()
        workspace = await create_workspace(
            db_session,
            user_id=user_id,
            name=f"{base_name}-{legacy_session_id[-8:]}",
            legacy_session_id=legacy_session_id,
        )

    dest_root = Path(settings.workspace_base_dir).resolve() / workspace.root_relpath
    _copy_legacy_tree_into_workspace(src_root=src_root, dest_root=dest_root)

    meta = await create_session_meta_with_id(
        db_session,
        session_id=legacy_session_id,
        workspace_id=workspace.workspace_id,
        user_id=user_id,
        title=session_title,
    )

    return {
        "workspace": workspace,
        "session": {
            "id": meta.session_id,
            "name": meta.title,
            "workspace_id": meta.workspace_id,
            "created_at": meta.created_at.isoformat(),
            "updated_at": meta.updated_at.isoformat(),
        },
    }
