"""PostgreSQL repository for `patrol_car`, `car_equipment`.

Requirements: ADM-002, RT-013, GFR-008

`current_geom` / `last_seen_at` are written with the database clock (SY-004).
"""

from datetime import datetime

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class PatrolCarRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, patrol_car_id: int) -> Row | None:
        raise NotImplementedError

    def update_position(self, patrol_car_id: int, lon: float, lat: float, status: str | None) -> bool:
        raise NotImplementedError

    def nearest_available(self, lon: float, lat: float, at: datetime, limit: int) -> list[Row]:
        raise NotImplementedError
