"""PostgreSQL repository for `resource_unavailability`.

Requirements: RT-008, RT-009, GFR-009
"""

from datetime import datetime

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class UnavailabilityRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def active_for(self, resource_column: str, resource_id: int, start: datetime, end: datetime) -> list[Row]:
        raise NotImplementedError
