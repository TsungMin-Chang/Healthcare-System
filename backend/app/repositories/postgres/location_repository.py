"""PostgreSQL repository for `location`.

Requirements: SD-001

Validate geometries in SQL: `ST_IsValid`, `ST_SRID(geom) = 4326`, inside the study region.
"""

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class LocationRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, location_id: int) -> Row | None:
        raise NotImplementedError

    def create(self, address: str | None, location_type: str, lon: float, lat: float) -> Row:
        raise NotImplementedError
