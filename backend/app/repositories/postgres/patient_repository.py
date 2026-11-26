"""PostgreSQL repository for `patient`, `patient_location`.

Requirements: PAT-001, SD-001

The national ID is stored only as `national_id_hash`; never select it into responses.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class PatientRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, patient_id: int) -> Row | None:
        raise NotImplementedError

    def search(self, q: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        raise NotImplementedError

    def create(self, values: Mapping[str, Any]) -> Row:
        raise NotImplementedError

    def add_location(self, patient_id: int, location_id: int, label: str | None, is_primary: bool) -> Row:
        raise NotImplementedError

    def primary_location(self, patient_id: int) -> Row | None:
        raise NotImplementedError
