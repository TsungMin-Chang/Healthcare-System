"""PostgreSQL repository for `care_request`.

Requirements: PAT-002
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class CareRequestRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, request_id: int) -> Row | None:
        raise NotImplementedError

    def create(self, values: Mapping[str, Any]) -> Row:
        raise NotImplementedError
