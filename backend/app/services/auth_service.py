"""Login, logout and the current user (SY-002)."""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.schemas.auth import CurrentUserRead, LoginRequest, TokenResponse


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def login(self, body: LoginRequest, ip_address: str | None) -> TokenResponse:
        """Verify the Argon2 hash, refuse inactive users, log success/failure in `auth_log`."""
        raise NotImplementedError

    def logout(self, principal: Principal, ip_address: str | None) -> None:
        """Log the logout; revoke the token's `jti` once a denylist exists."""
        raise NotImplementedError

    def current_user(self, principal: Principal) -> CurrentUserRead:
        raise NotImplementedError
