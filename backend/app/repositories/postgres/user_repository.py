"""PostgreSQL repository for `app_user`, `auth_log`.

Requirements: SY-002, ADM-002

Passwords are stored only as Argon2 hashes. `auth_log` is append-only: rows are inserted,
never updated or deleted.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, get_row, insert_row, update_row

# Every column except the password hash, which never leaves this repository through a list.
USER_COLUMNS = "user_id, username, role, doctor_id, crew_member_id, patient_id, is_active, updated_at"
USER_SELECT = f"SELECT {USER_COLUMNS} FROM app_user"
AUTH_LOG_SELECT = "SELECT auth_log_id, username, user_id, event, host(ip_address) AS ip_address, at FROM auth_log"


class UserRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, user_id: int) -> Row | None:
        return get_row(self.session, USER_SELECT, "user_id", user_id)

    def get_by_username(self, username: str) -> Row | None:
        """The account with its password hash, for login only."""
        return self.session.execute(
            text(f"SELECT {USER_COLUMNS}, password_hash FROM app_user WHERE username = :u"), {"u": username}
        ).one_or_none()

    def search(self, role: str | None, is_active: bool | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if role is not None:
            where.append("role = :role")
            params["role"] = role
        if is_active is not None:
            where.append("is_active = :active")
            params["active"] = is_active
        return fetch_page(self.session, USER_SELECT, where, params, "user_id", limit, offset)

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "app_user", values, USER_COLUMNS)

    def update(self, user_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "app_user", "user_id", user_id, values, USER_COLUMNS)

    # ------------------------------------------------------------ auth_log (append-only)
    def log_auth_event(self, username: str, user_id: int | None, event: str, ip_address: str | None) -> None:
        self.session.execute(
            text("INSERT INTO auth_log (username, user_id, event, ip_address) "
                 "VALUES (:username, :user_id, :event, CAST(:ip AS inet))"),
            {"username": username, "user_id": user_id, "event": event, "ip": ip_address},
        )

    def search_auth_log(
        self, username: str | None, event: str | None, at_from: datetime | None, at_before: datetime | None,
        limit: int, offset: int,
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        if username is not None:
            where.append("username = :username")
            params["username"] = username
        if event is not None:
            where.append("event = :event")
            params["event"] = event
        if at_from is not None:
            where.append("at >= :at_from")
            params["at_from"] = at_from
        if at_before is not None:
            where.append("at < :at_before")
            params["at_before"] = at_before
        return fetch_page(self.session, AUTH_LOG_SELECT, where, params, "at DESC, auth_log_id DESC", limit, offset)
