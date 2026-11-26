"""PostgreSQL repository for `area`.

Requirements: SD-001, SD-002, SD-006

Coverage uses `ST_Covers(area.geom, location.geom)` with the GiST index on `area.geom`.
"""

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class AreaRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, area_id: int) -> Row | None:
        raise NotImplementedError

    def search(self, area_type: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        raise NotImplementedError

    def areas_covering(self, location_id: int) -> list[Row]:
        raise NotImplementedError
