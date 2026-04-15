from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.session_meta import SessionMeta
from ..models.workspace import Workspace
from ..repositories.sessions import (
    create_session_meta,
    delete_session_meta,
    get_session_for_workspace,
    list_sessions_for_workspace,
    rename_session_meta,
    touch_session_meta,
)
from ..repositories.session_state_snapshots import record_session_state_snapshot
from ..schemas.workspace import SessionMetaResponse
from . import session_store as legacy_session_store


async def list_workspace_sessions(
    db_session: AsyncSession, *, workspace: Workspace
) -> list[dict[str, Any]]:
    metas = await list_sessions_for_workspace(
        db_session, workspace_id=workspace.workspace_id, user_id=workspace.user_id
    )
    sessions: list[dict[str, Any]] = []
    for meta in metas:
        messages = await legacy_session_store._read_messages(meta.session_id)  # noqa: SLF001
        last_message_preview = ""
        for item in reversed(messages):
            if item.get("localOnly"):
                continue
            content = str(item.get("content") or "").strip()
            if content:
                last_message_preview = legacy_session_store._preview_text(content)  # noqa: SLF001
                break
        sessions.append(
            {
                "id": meta.session_id,
                "name": meta.title,
                "workspace_id": meta.workspace_id,
                "created_at": meta.created_at.isoformat(),
                "updated_at": meta.updated_at.isoformat(),
                "message_count": len(messages),
                "last_message_preview": last_message_preview,
            }
        )
    return sessions


async def create_workspace_session(
    db_session: AsyncSession, *, workspace: Workspace, name: str = ""
) -> dict[str, Any]:
    meta = await create_session_meta(
        db_session,
        workspace_id=workspace.workspace_id,
        user_id=workspace.user_id,
        title=name,
    )
    welcome = [legacy_session_store._default_welcome_message()]  # noqa: SLF001
    redis = legacy_session_store._redis()  # noqa: SLF001
    await redis.set(
        legacy_session_store._session_messages_key(meta.session_id),  # noqa: SLF001
        legacy_session_store._json_dumps(welcome),  # noqa: SLF001
    )
    await record_session_state_snapshot(
        db_session,
        user_id=workspace.user_id,
        workspace_id=workspace.workspace_id,
        session_id=meta.session_id,
        source="redis_messages",
        payload={"messages": welcome},
        message_count=len(welcome),
    )
    return {
        "session": {
            "id": meta.session_id,
            "name": meta.title,
            "workspace_id": meta.workspace_id,
            "created_at": meta.created_at.isoformat(),
            "updated_at": meta.updated_at.isoformat(),
            "message_count": len(welcome),
            "last_message_preview": "",
        },
        "messages": welcome,
    }


async def get_workspace_session_detail(
    db_session: AsyncSession, *, workspace: Workspace, session_id: str
) -> dict[str, Any] | None:
    meta = await get_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace.workspace_id,
        user_id=workspace.user_id,
    )
    if meta is None:
        return None
    messages = await legacy_session_store._read_messages(session_id)  # noqa: SLF001
    return {
        "session": {
            "id": meta.session_id,
            "name": meta.title,
            "workspace_id": meta.workspace_id,
            "created_at": meta.created_at.isoformat(),
            "updated_at": meta.updated_at.isoformat(),
            "message_count": len(messages),
            "last_message_preview": "",
        },
        "messages": messages,
    }


async def rename_workspace_session(
    db_session: AsyncSession, *, workspace: Workspace, session_id: str, name: str
) -> dict[str, Any] | None:
    meta = await get_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace.workspace_id,
        user_id=workspace.user_id,
    )
    if meta is None:
        return None
    renamed = await rename_session_meta(db_session, meta, name)
    return {
        "id": renamed.session_id,
        "name": renamed.title,
        "workspace_id": renamed.workspace_id,
        "created_at": renamed.created_at.isoformat(),
        "updated_at": renamed.updated_at.isoformat(),
        "message_count": len(await legacy_session_store._read_messages(renamed.session_id)),  # noqa: SLF001
        "last_message_preview": "",
    }


async def save_workspace_session_messages(
    db_session: AsyncSession,
    *,
    workspace: Workspace,
    session_id: str,
    messages: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    meta = await get_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace.workspace_id,
        user_id=workspace.user_id,
    )
    if meta is None:
        return None
    normalized = legacy_session_store._safe_messages(messages)  # noqa: SLF001
    if not normalized:
        normalized = [legacy_session_store._default_welcome_message()]  # noqa: SLF001
    redis = legacy_session_store._redis()  # noqa: SLF001
    await redis.set(
        legacy_session_store._session_messages_key(session_id),  # noqa: SLF001
        legacy_session_store._json_dumps(normalized),  # noqa: SLF001
    )
    await record_session_state_snapshot(
        db_session,
        user_id=workspace.user_id,
        workspace_id=workspace.workspace_id,
        session_id=session_id,
        source="redis_messages",
        payload={"messages": normalized},
        message_count=len(normalized),
    )
    await touch_session_meta(db_session, meta)
    return await get_workspace_session_detail(
        db_session, workspace=workspace, session_id=session_id
    )


async def delete_workspace_session(
    db_session: AsyncSession, *, workspace: Workspace, session_id: str
) -> bool:
    meta = await get_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace.workspace_id,
        user_id=workspace.user_id,
    )
    if meta is None:
        return False
    redis = legacy_session_store._redis()  # noqa: SLF001
    await redis.delete(legacy_session_store._session_messages_key(session_id))  # noqa: SLF001
    await delete_session_meta(db_session, meta)
    return True
