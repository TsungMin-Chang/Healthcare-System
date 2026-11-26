"""PostgreSQL repository for `app_user`, `auth_log`.

Requirements: SY-002, ADM-002

Passwords are stored only as Argon2 hashes. `auth_log` is append-only.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class UserRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get_by_username(self, username: str) -> Row | None:
        raise NotImplementedError

    def create(self, values: Mapping[str, Any]) -> Row:
        raise NotImplementedError

    def update(self, user_id: int, values: Mapping[str, Any]) -> Row | None:
        raise NotImplementedError

    def log_auth_event(self, username: str, user_id: int | None, event: str, ip_address: str | None) -> None:
        raise NotImplementedError
