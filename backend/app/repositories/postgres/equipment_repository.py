"""PostgreSQL repository for `equipment`.

Requirements: ADM-002
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, get_row, insert_row, update_row

EQUIPMENT_COLUMNS = "equipment_id, name, equipment_type, description, updated_at"


class EquipmentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, equipment_id: int) -> Row | None:
        return get_row(self.session, f"SELECT {EQUIPMENT_COLUMNS} FROM equipment", "equipment_id", equipment_id)

    def search(self, equipment_type: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if equipment_type:
            where.append("equipment_type = :equipment_type")
            params["equipment_type"] = equipment_type
        return fetch_page(
            self.session, f"SELECT {EQUIPMENT_COLUMNS} FROM equipment", where, params, "equipment_id", limit, offset
        )

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "equipment", values, EQUIPMENT_COLUMNS)

    def update(self, equipment_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "equipment", "equipment_id", equipment_id, values, EQUIPMENT_COLUMNS)
