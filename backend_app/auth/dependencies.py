from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db_session
from ..repositories.users import get_user_by_user_id
from ..services.jwt_service import decode_access_token
from .exceptions import AuthAPIError


bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: str
    username: str
    email: str
    status: str


async def require_active_user(
    session: AsyncSession = Depends(get_db_session),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthAPIError(
            status_code=401,
            code="token_missing",
            message="Authorization bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims = decode_access_token(credentials.credentials)
    try:
        user = await get_user_by_user_id(session, str(claims["sub"]))
    except SQLAlchemyError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc
    if user is None:
        raise AuthAPIError(
            status_code=401,
            code="token_invalid",
            message="Token subject is not valid",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.status != "active":
        raise AuthAPIError(
            status_code=403,
            code="account_disabled",
            message="Account is disabled",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthenticatedPrincipal(
        user_id=user.user_id,
        username=user.username,
        email=user.email,
        status=user.status,
    )


async def optional_active_user(
    session: AsyncSession = Depends(get_db_session),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedPrincipal | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    return await require_active_user(session, credentials)
