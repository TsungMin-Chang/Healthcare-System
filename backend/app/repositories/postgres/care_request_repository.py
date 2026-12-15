"""PostgreSQL repository for `care_request`.

Requirements: PAT-002
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, get_row, insert_row, update_row

REQUEST_COLUMNS = (
    "request_id, patient_id, location_id, modality, window_start, window_end, specialty_code, "
    "preferred_doctor_id, notes, status, submitted_by, submitted_at, updated_at"
)


class CareRequestRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, request_id: int) -> Row | None:
        return get_row(self.session, f"SELECT {REQUEST_COLUMNS} FROM care_request", "request_id", request_id)

    def search(self, patient_id: int | None, status: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if patient_id is not None:
            where.append("patient_id = :patient_id")
            params["patient_id"] = patient_id
        if status is not None:
            where.append("status = :status")
            params["status"] = status
        return fetch_page(
            self.session, f"SELECT {REQUEST_COLUMNS} FROM care_request", where, params,
            "submitted_at DESC, request_id DESC", limit, offset,
        )

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "care_request", values, REQUEST_COLUMNS)

    def update(self, request_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "care_request", "request_id", request_id, values, REQUEST_COLUMNS)
