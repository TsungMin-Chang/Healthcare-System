"""Auth controller (SY-002)."""

from ipaddress import ip_address

from fastapi import APIRouter, Request, status

from app.api.deps import allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.errors import problem_responses
from app.schemas.auth import CurrentUserRead, LoginRequest, TokenResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"], responses=problem_responses(422))


def _client_ip(request: Request) -> str | None:
    """The caller's address for `auth_log.ip_address` (INET); None when it is not an IP address."""
    host = request.client.host if request.client else None
    try:
        return str(ip_address(host)) if host else None
    except ValueError:
        return None


@router.post("/login", responses=problem_responses(401))
def login(body: LoginRequest, request: Request, db: DbSession, settings: AppSettings) -> TokenResponse:
    """Exchange username and password for a bearer token. (SY-002)

    Verifies the Argon2 hash in `app_user`, rejects inactive users, and writes an
    `auth_log` row for both successful and failed attempts.
    """
    return AuthService(db, settings).login(body, _client_ip(request))


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[allow()], responses=problem_responses(401)
)
def logout(request: Request, user: CurrentUser, db: DbSession, settings: AppSettings) -> None:
    """End the session and log the logout; the client discards the token. (SY-002)"""
    AuthService(db, settings).logout(user, _client_ip(request))


@router.get("/me", dependencies=[allow()], responses=problem_responses(401))
def get_me(user: CurrentUser, db: DbSession, settings: AppSettings) -> CurrentUserRead:
    """Return the authenticated user and the patient/doctor/crew record it is linked to. (SY-002)"""
    return AuthService(db, settings).current_user(user)
