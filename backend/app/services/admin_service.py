"""Master data and accounts (ADM-002, SY-002): doctors, clinics, cars, crew, equipment, shifts, users.

Mostly CRUD over the matching repositories; map unique/exclusion violations to 409.
Implemented so far: user accounts and the login log (SY-002).
"""

from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.core.security import Principal, hash_password
from app.repositories.postgres.user_repository import UserRepository
from app.schemas.admin import AuthLogFilter, AuthLogRead, UserCreate, UserFilter, UserRead, UserUpdate
from app.schemas.common import Page

_LINKS = ("doctor_id", "crew_member_id", "patient_id")


class AdminService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._users = UserRepository(session)

    # ---------------------------------------------------------------- user accounts (SY-002)
    def list_users(self, filters: UserFilter) -> Page[UserRead]:
        rows, total = self._users.search(
            role=filters.role.value if filters.role else None,
            is_active=filters.is_active,
            limit=filters.limit,
            offset=filters.offset,
        )
        return Page[UserRead](
            items=[UserRead.model_validate(row) for row in rows], total=total, limit=filters.limit, offset=filters.offset
        )

    def get_user(self, user_id: int) -> UserRead:
        return UserRead.model_validate(self._user(user_id))

    def create_user(self, body: UserCreate) -> UserRead:
        """Hash the password (Argon2); the role/link CHECK in `app_user` backs up the request validation."""
        if self._users.username_taken(body.username):
            raise Conflict("username_taken", f"The username {body.username!r} is already in use.")
        for column in _LINKS:
            record_id = getattr(body, column)
            if record_id is None:
                continue
            if not self._users.record_exists(column, record_id):
                raise NotFound(column.removesuffix("_id").replace("_", " ").capitalize(), record_id)
            if self._users.linked_account(column, record_id) is not None:
                raise Conflict("account_exists", f"{column} {record_id} already has an account.")
        row = self._users.create(
            username=body.username,
            password_hash=hash_password(body.password.get_secret_value()),
            role=body.role.value,
            doctor_id=body.doctor_id,
            crew_member_id=body.crew_member_id,
            patient_id=body.patient_id,
        )
        self._session.commit()
        return UserRead.model_validate(row)

    def update_user(self, user_id: int, body: UserUpdate, principal: Principal) -> UserRead:
        """A password reset or a deactivation also ends the user's open sessions (their tokens stop working)."""
        self._user(user_id)
        if body.is_active is False and user_id == principal.user_id:
            raise Conflict("cannot_deactivate_self", "Administrators cannot deactivate their own account.")
        password_hash = hash_password(body.password.get_secret_value()) if body.password else None
        row = self._users.update(user_id, password_hash=password_hash, is_active=body.is_active)
        if password_hash is not None or body.is_active is False:
            self._users.revoke_all_sessions(user_id)
        self._session.commit()
        return UserRead.model_validate(row)

    def list_auth_logs(self, filters: AuthLogFilter) -> Page[AuthLogRead]:
        rows, total = self._users.search_auth_log(
            username=filters.username,
            event=filters.event.value if filters.event else None,
            at_from=filters.at_from,
            at_before=filters.at_before,
            limit=filters.limit,
            offset=filters.offset,
        )
        return Page[AuthLogRead](
            items=[AuthLogRead.model_validate(row) for row in rows],
            total=total,
            limit=filters.limit,
            offset=filters.offset,
        )

    def _user(self, user_id: int):  # noqa: ANN202 - a Row
        row = self._users.get(user_id)
        if row is None:
            raise NotFound("User", user_id)
        return row
