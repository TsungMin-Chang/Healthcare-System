"""PostgreSQL repository for `patrol_schedule`.

Requirements: SD-001, SD-002, SD-006

Weekday is PostgreSQL DOW (0 = Sunday); times are local (application time zone).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, update_row

SCHEDULE_COLUMNS = (
    "patrol_schedule_id, patrol_car_id, area_id, day_of_week, start_time, end_time, coverage_type, updated_at"
)


class PatrolScheduleRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, patrol_schedule_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {SCHEDULE_COLUMNS} FROM patrol_schedule WHERE patrol_schedule_id = :id"),
            {"id": patrol_schedule_id},
        ).one_or_none()

    def search(
        self, patrol_car_id: int | None, area_id: int | None, day_of_week: int | None, limit: int, offset: int
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        for column, value in (("patrol_car_id", patrol_car_id), ("area_id", area_id), ("day_of_week", day_of_week)):
            if value is not None:
                where.append(f"{column} = :{column}")
                params[column] = value
        return fetch_page(
            self.session,
            f"SELECT {SCHEDULE_COLUMNS} FROM patrol_schedule",
            where,
            params,
            "day_of_week, start_time, patrol_car_id",
            limit,
            offset,
        )

    def create(self, values: Mapping[str, Any]) -> Row:
        return self.session.execute(
            text(
                "INSERT INTO patrol_schedule (patrol_car_id, area_id, day_of_week, start_time, end_time, coverage_type) "
                "VALUES (:patrol_car_id, :area_id, :day_of_week, :start_time, :end_time, :coverage_type) "
                f"RETURNING {SCHEDULE_COLUMNS}"
            ),
            values,
        ).one()

    def update(self, patrol_schedule_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(
            self.session, "patrol_schedule", "patrol_schedule_id", patrol_schedule_id, values, SCHEDULE_COLUMNS
        )

    def delete(self, patrol_schedule_id: int) -> bool:
        result = self.session.execute(
            text("DELETE FROM patrol_schedule WHERE patrol_schedule_id = :id"), {"id": patrol_schedule_id}
        )
        return result.rowcount > 0

    def cars_covering(self, location_id: int, at: datetime) -> list[Row]:
        raise NotImplementedError  # SD-002 (step B2)

    def list_for_day(self, day_of_week: int) -> list[Row]:
        raise NotImplementedError  # SD-006 (step B4)
