from __future__ import annotations

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.exceptions import AuthAPIError
from ..auth.utils import normalize_email, normalize_username
from ..db import AuthBackendUnavailableError
from ..models.user import User
from ..repositories.users import (
    create_user,
    get_user_by_email,
    get_user_by_login,
    get_user_by_username_normalized,
    touch_last_login,
)
from .jwt_service import create_access_token
from .passwords import hash_password, verify_password


async def register_user(
    session: AsyncSession,
    *,
    username: str,
    email: str,
    password: str,
) -> tuple[User, str, int]:
    try:
        if await get_user_by_username_normalized(session, normalize_username(username)):
            raise AuthAPIError(status_code=409, code="username_taken", message="Username is already registered")
        if await get_user_by_email(session, normalize_email(email)):
            raise AuthAPIError(status_code=409, code="email_taken", message="Email is already registered")
        user = await create_user(
            session,
            username=username,
            email=email,
            password_hash=hash_password(password),
        )
    except AuthBackendUnavailableError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise AuthAPIError(
            status_code=409,
            code="invalid_input",
            message="User could not be created because a unique field already exists",
        ) from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc

    token, expires_in = create_access_token(user.user_id)
    return user, token, expires_in


async def authenticate_user(
    session: AsyncSession,
    *,
    login: str,
    password: str,
) -> tuple[User, str, int]:
    try:
        user = await get_user_by_login(session, login)
    except AuthBackendUnavailableError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc
    except SQLAlchemyError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc

    if user is None or not verify_password(user.password_hash, password):
        raise AuthAPIError(
            status_code=401,
            code="invalid_credentials",
            message="Invalid username/email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.status != "active":
        raise AuthAPIError(
            status_code=403,
            code="account_disabled",
            message="Account is disabled",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        await touch_last_login(session, user)
    except SQLAlchemyError as exc:
        await session.rollback()
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc
    token, expires_in = create_access_token(user.user_id)
    return user, token, expires_in
