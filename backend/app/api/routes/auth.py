"""Auth controller (SY-002)."""

from fastapi import APIRouter, status

from app.api.deps import allow
from app.core.errors import NotImplementedYet, problem_responses
from app.schemas.auth import CurrentUserRead, LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["Auth"], responses=problem_responses(422, 501))


@router.post("/login", responses=problem_responses(401))
def login(body: LoginRequest) -> TokenResponse:
    """Exchange username and password for a bearer token. (SY-002)

    Verifies the Argon2 hash in `app_user`, rejects inactive users, and writes an
    `auth_log` row for both successful and failed attempts.
    """
    raise NotImplementedYet()


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[allow()], responses=problem_responses(401)
)
def logout() -> None:
    """End the session and log the logout. (SY-002)"""
    raise NotImplementedYet()


@router.get("/me", dependencies=[allow()], responses=problem_responses(401))
def get_me() -> CurrentUserRead:
    """Return the authenticated user and the patient/doctor/crew record it is linked to. (SY-002)"""
    raise NotImplementedYet()
