"""PostgreSQL repository for `patrol_car`, `car_equipment`.

Requirements: ADM-002, RT-013, GFR-008

`current_geom` / `last_seen_at` are written with the database clock (SY-004).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import delete_row, fetch_page, get_row, insert_row, update_row

CAR_COLUMNS = (
    "patrol_car_id, plate_number, vehicle_model, status, ST_AsGeoJSON(current_geom)::json AS current_position, "
    "last_seen_at, depot_location_id, updated_at"
)
# car_equipment joined with its equipment row (flat; the service nests `equipment`).
CAR_EQUIPMENT_SELECT = (
    "SELECT ce.car_equipment_id, ce.patrol_car_id, ce.quantity, ce.expiration_date, ce.status, ce.updated_at, "
    "e.equipment_id, e.name, e.equipment_type, e.description, e.updated_at AS equipment_updated_at "
    "FROM car_equipment ce JOIN equipment e ON e.equipment_id = ce.equipment_id"
)


class PatrolCarRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ patrol cars
    def get(self, patrol_car_id: int) -> Row | None:
        return get_row(self.session, f"SELECT {CAR_COLUMNS} FROM patrol_car", "patrol_car_id", patrol_car_id)

    def search(self, status: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if status:
            where.append("status = :status")
            params["status"] = status
        return fetch_page(
            self.session, f"SELECT {CAR_COLUMNS} FROM patrol_car", where, params, "patrol_car_id", limit, offset
        )

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "patrol_car", values, CAR_COLUMNS)

    def update(self, patrol_car_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "patrol_car", "patrol_car_id", patrol_car_id, values, CAR_COLUMNS)

    def update_position(self, patrol_car_id: int, lon: float, lat: float, status: str | None) -> bool:
        raise NotImplementedError  # RT-013

    def nearest_available(self, lon: float, lat: float, at: datetime, limit: int) -> list[Row]:
        raise NotImplementedError  # RT-005

    # ------------------------------------------------------------ equipment carried by a car
    def list_equipment(self, patrol_car_id: int) -> list[Row]:
        return list(
            self.session.execute(
                text(f"{CAR_EQUIPMENT_SELECT} WHERE ce.patrol_car_id = :car ORDER BY e.equipment_type, e.name"),
                {"car": patrol_car_id},
            ).all()
        )

    def get_equipment(self, patrol_car_id: int, car_equipment_id: int) -> Row | None:
        return self.session.execute(
            text(f"{CAR_EQUIPMENT_SELECT} WHERE ce.patrol_car_id = :car AND ce.car_equipment_id = :id"),
            {"car": patrol_car_id, "id": car_equipment_id},
        ).one_or_none()

    def add_equipment(self, patrol_car_id: int, values: Mapping[str, Any]) -> Row:
        new_id = insert_row(
            self.session, "car_equipment", {**values, "patrol_car_id": patrol_car_id}, "car_equipment_id"
        ).car_equipment_id
        return self.get_equipment(patrol_car_id, new_id)  # type: ignore[return-value]

    def update_equipment(self, patrol_car_id: int, car_equipment_id: int, values: Mapping[str, Any]) -> Row | None:
        if update_row(self.session, "car_equipment", "car_equipment_id", car_equipment_id, values, "car_equipment_id"):
            return self.get_equipment(patrol_car_id, car_equipment_id)
        return None

    def remove_equipment(self, patrol_car_id: int, car_equipment_id: int) -> bool:
        return delete_row(
            self.session, "car_equipment", "car_equipment_id", car_equipment_id, "patrol_car_id = :car", car=patrol_car_id
        )
