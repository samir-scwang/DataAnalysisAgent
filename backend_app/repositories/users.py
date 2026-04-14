from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.utils import normalize_email, normalize_username, resolve_login_kind
from ..models.user import User


async def get_user_by_user_id(session: AsyncSession, user_id: str) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_username_normalized(session: AsyncSession, username_normalized: str) -> User | None:
    result = await session.execute(
        select(User).where(User.username_normalized == username_normalized)
    )
    return result.scalar_one_or_none()


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_login(session: AsyncSession, login: str) -> User | None:
    if resolve_login_kind(login) == "email":
        return await get_user_by_email(session, normalize_email(login))
    return await get_user_by_username_normalized(session, normalize_username(login))


async def create_user(
    session: AsyncSession,
    *,
    username: str,
    email: str,
    password_hash: str,
) -> User:
    user = User(
        username=username.strip(),
        username_normalized=normalize_username(username),
        email=normalize_email(email),
        password_hash=password_hash,
        status="active",
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def touch_last_login(session: AsyncSession, user: User) -> User:
    user.last_login_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(user)
    return user
