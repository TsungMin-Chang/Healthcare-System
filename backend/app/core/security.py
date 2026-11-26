"""Authentication and role checks (SY-002).

* Passwords: Argon2id hashes (`app_user.password_hash`).
* Tokens: short-lived HS256 JWTs carrying the user's id, role and linked
  patient/doctor/crew id. Every endpoint except login, health and the public
  privacy notice requires a bearer token.
* Roles: `require_roles(...)` is the coarse, per-endpoint check. Row-level rules
  ("patients see only their own records", "doctors see patients they have
  appointments with") belong in the service layer.
"""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.timeutils import utc_now
from app.schemas.enums import Role

_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False, description="JWT from POST /api/auth/login")


class Principal(BaseModel):
    """The authenticated user, decoded from the bearer token."""

    user_id: int
    username: str
    role: Role
    patient_id: int | None = None
    doctor_id: int | None = None
    crew_member_id: int | None = None
    token_id: str | None = None


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


# ---------------------------------------------------------------- tokens
def create_access_token(principal: Principal, settings: Settings) -> tuple[str, datetime]:
    issued = utc_now()
    expires = issued + timedelta(minutes=settings.jwt_expire_minutes)
    claims = {
        "sub": str(principal.user_id),
        "username": principal.username,
        "role": principal.role.value,
        "patient_id": principal.patient_id,
        "doctor_id": principal.doctor_id,
        "crew_member_id": principal.crew_member_id,
        "jti": uuid.uuid4().hex,
        "iat": issued,
        "exp": expires,
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm)
    return token, expires


def decode_access_token(token: str, settings: Settings) -> Principal:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "role"]},
        )
        return Principal(
            user_id=int(claims["sub"]),
            username=claims.get("username", ""),
            role=Role(claims["role"]),
            patient_id=claims.get("patient_id"),
            doctor_id=claims.get("doctor_id"),
            crew_member_id=claims.get("crew_member_id"),
            token_id=claims.get("jti"),
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Token expired.") from exc
    except (jwt.InvalidTokenError, ValueError, KeyError) as exc:
        raise _unauthorized("Invalid token.") from exc


def _unauthorized(detail: str) -> ApiError:
    return ApiError(401, "unauthorized", detail, headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- FastAPI dependencies
def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Bearer token required.")
    # TODO(SY-002): reject tokens revoked by POST /auth/logout (needs a token denylist).
    return decode_access_token(credentials.credentials, settings)


def require_roles(*roles: Role) -> Callable[..., Principal]:
    """Dependency factory. No roles = any authenticated user.

    The returned callable carries `.roles`, which `app.main` copies into the OpenAPI
    spec as `x-roles` so the frontend can see who may call each endpoint.
    """
    allowed = frozenset(roles)

    def dependency(principal: Annotated[Principal, Depends(get_current_principal)]) -> Principal:
        if allowed and principal.role not in allowed:
            raise ApiError(403, "forbidden", f"Requires role: {', '.join(sorted(r.value for r in allowed))}.")
        return principal

    dependency.roles = tuple(sorted(r.value for r in allowed))  # type: ignore[attr-defined]
    return dependency
