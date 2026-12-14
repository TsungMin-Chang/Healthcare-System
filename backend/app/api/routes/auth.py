"""Auth controller (SY-002)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import allow
from app.core.audit import client_ip
from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.errors import problem_responses
from app.core.security import Principal, get_current_principal
from app.schemas.auth import CurrentUserRead, LoginRequest, TokenResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"], responses=problem_responses(422))


def get_auth_service(
    session: Annotated[Session, Depends(get_db_session)], settings: Annotated[Settings, Depends(get_settings)]
) -> AuthService:
    return AuthService(session, settings)


Service = Annotated[AuthService, Depends(get_auth_service)]
CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


@router.post("/login", responses=problem_responses(401, 429))
def login(body: LoginRequest, request: Request, service: Service) -> TokenResponse:
    """Exchange username and password for a bearer token. (SY-002)

    Verifies the Argon2 hash in `app_user` and refuses deactivated accounts. Every attempt is
    written to `auth_log`. After repeated failures for one username, attempts are refused with
    429 for a while (`LOGIN_MAX_FAILURES` within `LOGIN_LOCKOUT_MINUTES`). The token is valid until
    `expires_at` or logout, whichever comes first.
    """
    return service.login(body, client_ip(request))


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[allow()], responses=problem_responses(401)
)
def logout(request: Request, principal: CurrentPrincipal, service: Service) -> None:
    """End the session: the token stops working immediately, and the logout is logged. (SY-002)"""
    service.logout(principal, client_ip(request))


@router.get("/me", dependencies=[allow()], responses=problem_responses(401))
def get_me(principal: CurrentPrincipal, service: Service) -> CurrentUserRead:
    """Return the authenticated user and the patient/doctor/crew record it is linked to. (SY-002)"""
    return service.current_user(principal)
