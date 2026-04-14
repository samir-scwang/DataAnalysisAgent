from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from ..auth.exceptions import AuthAPIError
from ..settings import settings


REQUIRED_CLAIMS = ["sub", "iss", "iat", "exp", "jti"]


def _get_secret() -> str:
    secret = settings.jwt_secret.strip()
    if len(secret) < 32:
        raise AuthAPIError(
            status_code=503,
            code="auth_backend_unavailable",
            message="JWT secret is missing or too weak",
        )
    return secret


def create_access_token(user_id: str) -> tuple[str, int]:
    secret = _get_secret()
    now = datetime.now(timezone.utc)
    expires_in = settings.jwt_access_ttl_seconds
    payload = {
        "sub": user_id,
        "iss": settings.jwt_issuer,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        "jti": uuid4().hex,
    }
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token, expires_in


def decode_access_token(token: str) -> dict[str, str | int]:
    secret = _get_secret()
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            options={"require": REQUIRED_CLAIMS},
        )
    except ExpiredSignatureError as exc:
        raise AuthAPIError(
            status_code=401,
            code="token_expired",
            message="Access token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InvalidTokenError as exc:
        raise AuthAPIError(
            status_code=401,
            code="token_invalid",
            message="Access token is invalid",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return claims
