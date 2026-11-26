"""PostgreSQL repository for `crew_member`, `car_crew_assignment`.

Requirements: ADM-002, ADM-001, GFR-008

The EXCLUDE constraint on `car_crew_assignment` rejects overlapping shifts (map to 409
`shift_overlap`).
"""

from datetime import datetime

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class CrewRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def crew_on_shift(self, patrol_car_id: int, at: datetime) -> list[Row]:
        raise NotImplementedError
