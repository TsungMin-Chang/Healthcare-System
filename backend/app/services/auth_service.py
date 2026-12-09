"""Login, logout, the current user, user accounts and the login log (SY-002).

* Login checks the Argon2 hash in `app_user.password_hash` and issues a short-lived JWT
  (`app.core.security.create_access_token`). Every attempt is written to `auth_log`:
  `login` on success, `login_failed` for an unknown user, a wrong password or an inactive account.
  The answer to a failed login is always the same 401, so it does not reveal which usernames exist.
* Logout writes a `logout` row. Simplification (FR v3 "Design status"): there is no token denylist,
  so the client discards the token and tokens expire after `JWT_EXPIRE_MINUTES`.
* Accounts are managed by the administrator: create (the password is hashed here and never
  stored or returned in plain text), reset the password, (de)activate.
"""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, NotFound
from app.core.security import Principal, create_access_token, hash_password, verify_password
from app.repositories.postgres.user_repository import UserRepository
from app.schemas.admin import AuthLogFilter, AuthLogRead, UserCreate, UserFilter, UserRead, UserUpdate
from app.schemas.auth import CurrentUserRead, LoginRequest, TokenResponse
from app.schemas.common import Page
from app.schemas.enums import Role
from app.services.paging import to_page

# Verified when the username does not exist, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = hash_password("not-a-real-password")


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._users = UserRepository(session)

    @staticmethod
    def _current(row) -> CurrentUserRead:
        return CurrentUserRead(
            user_id=row.user_id, username=row.username, role=row.role,
            patient_id=row.patient_id, doctor_id=row.doctor_id, crew_member_id=row.crew_member_id,
        )

    # ------------------------------------------------------------ login / logout / me
    def login(self, body: LoginRequest, ip_address: str | None) -> TokenResponse:
        row = self._users.get_by_username(body.username)
        password = body.password.get_secret_value()
        valid = verify_password(password, row.password_hash if row is not None else _DUMMY_HASH)
        if row is None or not valid or not row.is_active:
            self._users.log_auth_event(body.username, row.user_id if row is not None else None, "login_failed", ip_address)
            self._session.commit()
            raise ApiError(401, "invalid_credentials", "Wrong username or password, or the account is inactive.",
                           headers={"WWW-Authenticate": "Bearer"})
        principal = Principal(
            user_id=row.user_id, username=row.username, role=Role(row.role),
            patient_id=row.patient_id, doctor_id=row.doctor_id, crew_member_id=row.crew_member_id,
        )
        token, expires = create_access_token(principal, self._settings)
        self._users.log_auth_event(row.username, row.user_id, "login", ip_address)
        self._session.commit()
        return TokenResponse(access_token=token, expires_at=expires, user=self._current(row))

    def logout(self, principal: Principal, ip_address: str | None) -> None:
        self._users.log_auth_event(principal.username, principal.user_id, "logout", ip_address)
        self._session.commit()

    def current_user(self, principal: Principal) -> CurrentUserRead:
        row = self._users.get(principal.user_id)
        if row is None or not row.is_active:
            raise ApiError(401, "unauthorized", "The account no longer exists or is inactive.",
                           headers={"WWW-Authenticate": "Bearer"})
        return self._current(row)

    # ------------------------------------------------------------ accounts (administrator)
    def list_users(self, filters: UserFilter) -> Page[UserRead]:
        rows, total = self._users.search(
            filters.role.value if filters.role else None, filters.is_active, filters.limit, filters.offset,
        )
        return to_page(rows, total, filters, UserRead)

    def get_user(self, user_id: int) -> UserRead:
        row = self._users.get(user_id)
        if row is None:
            raise NotFound("User", user_id)
        return UserRead.model_validate(row)

    def create_user(self, body: UserCreate) -> UserRead:
        values = {
            "username": body.username, "password_hash": hash_password(body.password.get_secret_value()),
            "role": body.role.value, "doctor_id": body.doctor_id, "crew_member_id": body.crew_member_id,
            "patient_id": body.patient_id,
        }
        with database_errors(self._session):   # duplicate username or linked id -> 409, unknown id -> 404
            row = self._users.create(values)
            self._session.commit()
        return UserRead.model_validate(row)

    def update_user(self, user_id: int, body: UserUpdate) -> UserRead:
        values = {}
        if body.password is not None:
            values["password_hash"] = hash_password(body.password.get_secret_value())
        if body.is_active is not None:
            values["is_active"] = body.is_active
        with database_errors(self._session):
            row = self._users.update(user_id, values) if values else self._users.get(user_id)
            if row is None:
                raise NotFound("User", user_id)
            self._session.commit()
        return UserRead.model_validate(row)

    def list_auth_logs(self, filters: AuthLogFilter) -> Page[AuthLogRead]:
        rows, total = self._users.search_auth_log(
            filters.username, filters.event.value if filters.event else None, filters.at_from, filters.at_before,
            filters.limit, filters.offset,
        )
        return to_page(rows, total, filters, AuthLogRead)
