"""PostgreSQL repository for `route`, `route_stop`.

Requirements: SD-003, SD-004, RT-003, RT-007

A new plan is a new `version` that supersedes the old one; only one active route per car and
day (unique index `one_active_route_per_car_day`).
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.schema_version import is_v3
from app.repositories.postgres.sql import fetch_page

ROUTE_COLUMNS = (
    "route_id, patrol_car_id, route_date, version, is_active, reason, supersedes_route_id, "
    "distance_km::float AS distance_km, est_minutes::float AS est_minutes, computed_at"
)


class RouteRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, route_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {ROUTE_COLUMNS}, ST_AsGeoJSON(geom)::json AS geometry FROM route WHERE route_id = :id"),
            {"id": route_id},
        ).one_or_none()

    def stops(self, route_id: int) -> list[Row]:
        """Stops in order, with their point; `alert_id` is NULL on v3 (stops there point to trips)."""
        if is_v3(self.session):
            alert = "NULL::int AS alert_id, s.stop_type, s.trip_id"
        else:
            alert = "s.alert_id, NULL::text AS stop_type, NULL::int AS trip_id"
        return list(
            self.session.execute(
                text(
                    f"SELECT s.route_stop_id, s.stop_seq, s.location_id, ST_AsGeoJSON(l.geom)::json AS point, "
                    f"       s.appointment_id, {alert}, s.eta, s.delay_minutes::float AS delay_minutes, "
                    "       s.arrived_at, s.reachable "
                    "  FROM route_stop s JOIN location l ON l.location_id = s.location_id "
                    " WHERE s.route_id = :id ORDER BY s.stop_seq"
                ),
                {"id": route_id},
            ).all()
        )

    def get_with_stops(self, route_id: int) -> tuple[Row, list[Row]] | None:
        route = self.get(route_id)
        return (route, self.stops(route_id)) if route else None

    def search(
        self, patrol_car_id: int | None, route_date: date | None, active_only: bool, limit: int, offset: int
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        if patrol_car_id is not None:
            where.append("patrol_car_id = :car")
            params["car"] = patrol_car_id
        if route_date is not None:
            where.append("route_date = :d")
            params["d"] = route_date
        if active_only:
            where.append("is_active")
        return fetch_page(
            self.session, f"SELECT {ROUTE_COLUMNS} FROM route", where, params,
            "route_date DESC, patrol_car_id, version DESC", limit, offset,
        )

    def active_for(self, patrol_car_id: int, route_date: date) -> Row | None:
        return self.session.execute(
            text("SELECT route_id, version FROM route WHERE patrol_car_id = :c AND route_date = :d AND is_active"),
            {"c": patrol_car_id, "d": route_date},
        ).one_or_none()

    def next_version(self, patrol_car_id: int, route_date: date) -> int:
        return self.session.execute(
            text("SELECT coalesce(max(version), 0) + 1 FROM route WHERE patrol_car_id = :c AND route_date = :d"),
            {"c": patrol_car_id, "d": route_date},
        ).scalar_one()

    def deactivate(self, route_id: int) -> None:
        self.session.execute(
            text("UPDATE route SET is_active = false, updated_at = now() WHERE route_id = :id"), {"id": route_id}
        )

    def insert_version(self, values: Mapping[str, Any], stops: list[Mapping[str, Any]]) -> int:
        """Insert a route (geometry as GeoJSON in `values['geojson']`, may be None) and its stops.

        Each stop: stop_seq, location_id, appointment_id or alert_id (RT-007), eta, delay_minutes, reachable, and on v3
        stop_type ('depot', 'home_visit', 'pickup', 'dropoff') and trip_id.
        """
        route_id = self.session.execute(
            text(
                "INSERT INTO route (patrol_car_id, route_date, version, is_active, reason, supersedes_route_id, "
                "                   geom, distance_km, est_minutes) "
                "VALUES (:patrol_car_id, :route_date, :version, true, :reason, :supersedes_route_id, "
                "        ST_SetSRID(ST_GeomFromGeoJSON(CAST(:geojson AS text)), 4326), :distance_km, :est_minutes) "
                "RETURNING route_id"
            ),
            values,
        ).scalar_one()
        v3 = is_v3(self.session)
        for stop in stops:
            if v3:
                sql = (
                    "INSERT INTO route_stop (route_id, stop_seq, location_id, stop_type, appointment_id, trip_id, eta, "
                    "                        delay_minutes, reachable) "
                    "VALUES (:route_id, :stop_seq, :location_id, :stop_type, :appointment_id, :trip_id, :eta, "
                    "        :delay_minutes, :reachable)"
                )
            else:
                sql = (
                    "INSERT INTO route_stop (route_id, stop_seq, location_id, appointment_id, alert_id, eta, delay_minutes, "
                    "                        reachable) "
                    "VALUES (:route_id, :stop_seq, :location_id, :appointment_id, :alert_id, :eta, :delay_minutes, :reachable)"
                )
            self.session.execute(text(sql), {"stop_type": None, "trip_id": None, "alert_id": None, **stop, "route_id": route_id})
        return route_id

    def fixed_trip_stops(self, patrol_car_id: int, day_start, day_end) -> list[Row]:
        """v3: the car's pickups that day (booked times), with both ends' coordinates."""
        return list(
            self.session.execute(
                text(
                    "SELECT t.trip_id, t.pickup_location_id, ST_X(lp.geom) AS p_lon, ST_Y(lp.geom) AS p_lat, "
                    "       t.destination_location_id, ST_X(ld.geom) AS d_lon, ST_Y(ld.geom) AS d_lat, "
                    "       t.planned_pickup_at, t.planned_arrival_at "
                    "  FROM trip t JOIN location lp ON lp.location_id = t.pickup_location_id "
                    "  JOIN location ld ON ld.location_id = t.destination_location_id "
                    " WHERE t.patrol_car_id = :car AND t.status IN ('scheduled', 'en_route', 'picked_up', 'arrived') "
                    "   AND t.planned_pickup_at >= :s AND t.planned_pickup_at < :e "
                    " ORDER BY t.planned_pickup_at"
                ),
                {"car": patrol_car_id, "s": day_start, "e": day_end},
            ).all()
        )

    def active_on(self, route_date: date) -> list[Row]:
        """Active routes of every car on a day (RT-003 checks them after each traffic change)."""
        return list(self.session.execute(
            text("SELECT route_id, patrol_car_id, route_date FROM route WHERE route_date = :d AND is_active "
                 "ORDER BY patrol_car_id"), {"d": route_date},
        ).all())

    def mark_arrived(self, route_id: int, stop_seq: int) -> None:
        """RT-013 simulator: the car reached the stop."""
        self.session.execute(text(
            "UPDATE route_stop SET arrived_at = coalesce(arrived_at, now()), updated_at = now() "
            "WHERE route_id = :r AND stop_seq = :s"), {"r": route_id, "s": stop_seq})
