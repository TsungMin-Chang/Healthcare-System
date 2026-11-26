"""PostgreSQL repository for `appointment`.

Requirements: GFR-011, GFR-009, ADM-001

Booking relies on the EXCLUDE constraints (doctor and car time ranges); map the
exclusion_violation (SQLSTATE 23P01) to 409 `booking_conflict`.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class AppointmentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, appointment_id: int) -> Row | None:
        raise NotImplementedError

    def insert(self, values: Mapping[str, Any]) -> Row:
        raise NotImplementedError

    def list_for_day(self, start: datetime, end: datetime, area_id: int | None) -> list[Row]:
        raise NotImplementedError

    def overlapping(self, resource_column: str, resource_id: int, start: datetime, end: datetime) -> list[Row]:
        raise NotImplementedError
