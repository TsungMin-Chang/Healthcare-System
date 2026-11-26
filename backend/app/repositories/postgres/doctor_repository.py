"""PostgreSQL repository for `doctor`, `specialty`, `doctor_availability`, `doctor_slot`.

Requirements: ADM-002, GFR-001, GFR-007

`doctor_slot` rows are generated for the next 14 days from `doctor_availability` (worker
job).
"""

from datetime import datetime

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class DoctorRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, doctor_id: int) -> Row | None:
        raise NotImplementedError

    def free_slots(self, doctor_id: int, starts_from: datetime, starts_before: datetime) -> list[Row]:
        raise NotImplementedError
