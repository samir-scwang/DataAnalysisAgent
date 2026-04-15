from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.session_meta import SessionMeta


async def list_sessions_for_workspace(
    session: AsyncSession, workspace_id: str, user_id: str
) -> list[SessionMeta]:
    result = await session.execute(
        select(SessionMeta)
        .where(
            SessionMeta.workspace_id == workspace_id,
            SessionMeta.user_id == user_id,
        )
        .order_by(SessionMeta.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_session_for_workspace(
    session: AsyncSession, session_id: str, workspace_id: str, user_id: str
) -> SessionMeta | None:
    result = await session.execute(
        select(SessionMeta).where(
            SessionMeta.session_id == session_id,
            SessionMeta.workspace_id == workspace_id,
            SessionMeta.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def get_session_by_id_for_user(
    session: AsyncSession, session_id: str, user_id: str
) -> SessionMeta | None:
    result = await session.execute(
        select(SessionMeta).where(
            SessionMeta.session_id == session_id,
            SessionMeta.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def create_session_meta(
    session: AsyncSession, *, workspace_id: str, user_id: str, title: str = ""
) -> SessionMeta:
    meta = SessionMeta(
        session_id=SessionMeta.new_id(),
        workspace_id=workspace_id,
        user_id=user_id,
        title=(title or "").strip() or "New Session",
        status="active",
    )
    session.add(meta)
    await session.commit()
    await session.refresh(meta)
    return meta


async def create_session_meta_with_id(
    session: AsyncSession,
    *,
    session_id: str,
    workspace_id: str,
    user_id: str,
    title: str = "",
) -> SessionMeta:
    meta = SessionMeta(
        session_id=(session_id or "").strip(),
        workspace_id=workspace_id,
        user_id=user_id,
        title=(title or "").strip() or "Imported Session",
        status="active",
    )
    session.add(meta)
    await session.commit()
    await session.refresh(meta)
    return meta


async def rename_session_meta(
    session: AsyncSession, meta: SessionMeta, title: str
) -> SessionMeta:
    meta.title = (title or "").strip() or meta.title
    await session.commit()
    await session.refresh(meta)
    return meta


async def touch_session_meta(session: AsyncSession, meta: SessionMeta) -> SessionMeta:
    # `updated_at` uses onupdate; assigning to itself is enough to mark dirty.
    meta.title = meta.title
    await session.commit()
    await session.refresh(meta)
    return meta


async def delete_session_meta(session: AsyncSession, meta: SessionMeta) -> None:
    await session.delete(meta)
    await session.commit()
