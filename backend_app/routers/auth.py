from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.dependencies import AuthenticatedPrincipal, require_active_user
from ..auth.exceptions import AuthAPIError
from ..db import get_db_session
from ..repositories.users import get_user_by_user_id
from ..schemas.auth import AuthResponse, LoginRequest, MeResponse, RegisterRequest, UserResponse
from ..services.auth_rate_limit import enforce_login_rate_limit, enforce_register_rate_limit
from ..services.auth_service import authenticate_user, register_user


router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
):
    await enforce_register_rate_limit(request)
    user, token, expires_in = await register_user(
        session,
        username=payload.username,
        email=payload.email,
        password=payload.password,
    )
    return AuthResponse(
        user=UserResponse.model_validate(user),
        access_token=token,
        expires_in=expires_in,
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
):
    await enforce_login_rate_limit(request, payload.login)
    user, token, expires_in = await authenticate_user(
        session,
        login=payload.login,
        password=payload.password,
    )
    return AuthResponse(
        user=UserResponse.model_validate(user),
        access_token=token,
        expires_in=expires_in,
    )


@router.get("/me", response_model=MeResponse)
async def me(
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        user = await get_user_by_user_id(session, principal.user_id)
    except SQLAlchemyError as exc:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="Authentication backend is unavailable",
        ) from exc
    return MeResponse(user=UserResponse.model_validate(user))
