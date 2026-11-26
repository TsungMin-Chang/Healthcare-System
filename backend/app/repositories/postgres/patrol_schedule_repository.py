"""PostgreSQL repository for `patrol_schedule`.

Requirements: SD-001, SD-002, SD-006

Weekday is PostgreSQL DOW (0 = Sunday); times are local (application time zone).
"""

from datetime import datetime

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class PatrolScheduleRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def cars_covering(self, location_id: int, at: datetime) -> list[Row]:
        raise NotImplementedError

    def list_for_day(self, day_of_week: int) -> list[Row]:
        raise NotImplementedError
