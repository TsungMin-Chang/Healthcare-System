"""Authentication and role checks (SY-002).

* Passwords: Argon2id hashes (`app_user.password_hash`).
* Tokens: short-lived HS256 JWTs carrying the user's id, role and linked
  patient/doctor/crew id. Every endpoint except login, health and the public
  privacy notice requires a bearer token.
* Sessions: each token's `jti` has an `auth_session` row. A token is accepted only
  while that session is open (not logged out, not expired) and the user is active,
  so logout, deactivation and password resets take effect immediately.
* Roles: `require_roles(...)` is the coarse, per-endpoint check. Row-level rules
  ("patients see only their own records", "doctors see patients they have
  appointments with") belong in the service layer.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db_session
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


def password_needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with older Argon2 parameters (rehash it at the next login)."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# Verified against when the username does not exist, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("not-a-password")


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


# ---------------------------------------------------------------- tokens
@dataclass(frozen=True)
class IssuedToken:
    token: str
    token_id: str  # the JWT `jti` = auth_session.session_id
    expires_at: datetime


def create_access_token(principal: Principal, settings: Settings) -> IssuedToken:
    """Sign a token. It is accepted only after its session is stored (`AuthService.start_session`)."""
    issued = utc_now()
    expires = issued + timedelta(minutes=settings.jwt_expire_minutes)
    token_id = uuid.uuid4().hex
    claims = {
        "sub": str(principal.user_id),
        "username": principal.username,
        "role": principal.role.value,
        "patient_id": principal.patient_id,
        "doctor_id": principal.doctor_id,
        "crew_member_id": principal.crew_member_id,
        "jti": token_id,
        "iat": issued,
        "exp": expires,
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm)
    return IssuedToken(token, token_id, expires)


def decode_access_token(token: str, settings: Settings) -> Principal:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "role", "jti"]},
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


_SESSION_OPEN = text(
    "SELECT 1 FROM auth_session s JOIN app_user u ON u.user_id = s.user_id"
    " WHERE s.session_id = :token_id AND s.user_id = :user_id AND s.revoked_at IS NULL"
    " AND s.expires_at > now() AND u.is_active"
)


def session_is_open(session: Session, principal: Principal) -> bool:
    row = session.execute(_SESSION_OPEN, {"token_id": principal.token_id, "user_id": principal.user_id}).first()
    return row is not None


# ---------------------------------------------------------------- FastAPI dependencies
def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[Session, Depends(get_db_session)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Bearer token required.")
    principal = decode_access_token(credentials.credentials, settings)
    if not session_is_open(session, principal):
        raise _unauthorized("Session ended (logged out, expired or account deactivated). Log in again.")
    return principal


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
