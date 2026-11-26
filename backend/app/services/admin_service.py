"""Master data and accounts (ADM-002, SY-002): doctors, clinics, cars, crew, equipment, shifts, users.

Mostly CRUD over the matching repositories; map unique/exclusion violations to 409.
"""

from sqlalchemy.orm import Session

from app.schemas.admin import UserCreate, UserRead


class AdminService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_user(self, body: UserCreate) -> UserRead:
        """Hash the password (Argon2); the role/link CHECK in `app_user` backs up the request validation."""
        raise NotImplementedError
