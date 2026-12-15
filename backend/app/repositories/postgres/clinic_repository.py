"""PostgreSQL repository for `clinic`.

Requirements: ADM-002
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, get_row, insert_row, update_row

CLINIC_COLUMNS = "clinic_id, name, phone, location_id, updated_at"


class ClinicRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, clinic_id: int) -> Row | None:
        return get_row(self.session, f"SELECT {CLINIC_COLUMNS} FROM clinic", "clinic_id", clinic_id)

    def search(self, limit: int, offset: int) -> tuple[list[Row], int]:
        return fetch_page(self.session, f"SELECT {CLINIC_COLUMNS} FROM clinic", [], {}, "clinic_id", limit, offset)

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "clinic", values, CLINIC_COLUMNS)

    def update(self, clinic_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "clinic", "clinic_id", clinic_id, values, CLINIC_COLUMNS)
