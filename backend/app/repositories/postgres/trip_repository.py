"""PostgreSQL repository for `trip`, plus the notification and plan-change rows that trips and urgent
cases write (v3).

Requirements: PAT-003, GFR-008, GFR-013, RT-011, SY-001

The trigger `check_car_free` refuses a pickup for a non-hospital appointment and any overlap with
the car's home visits (SQLSTATE 23P01); the EXCLUDE on `trip` refuses overlapping trips of one car.
"""

import json
from collections.abc import Mapping
from datetime import datetime, time
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, update_row

TRIP_SELECT = """
SELECT t.trip_id, t.kind, t.status, t.patient_id, t.appointment_id, t.alert_id, t.mobility_need, t.notes,
       t.patrol_car_id, c.plate_number, c.status AS car_status,
       t.planned_pickup_at, t.planned_arrival_at, t.picked_up_at, t.arrived_at, t.requested_by, t.requested_at, t.updated_at,
       t.pickup_location_id, lp.address AS pickup_address, lp.location_type AS pickup_type,
       ST_AsGeoJSON(lp.geom)::json AS pickup_geometry, lp.updated_at AS pickup_updated_at,
       t.destination_location_id, ld.address AS destination_address, ld.location_type AS destination_type,
       ST_AsGeoJSON(ld.geom)::json AS destination_geometry, ld.updated_at AS destination_updated_at
  FROM trip t
  JOIN location lp ON lp.location_id = t.pickup_location_id
  JOIN location ld ON ld.location_id = t.destination_location_id
  LEFT JOIN patrol_car c ON c.patrol_car_id = t.patrol_car_id"""

# Equipment a car must carry (in working order) for each mobility need (GFR-008).
EQUIPMENT_FOR = {"wheelchair": "wheelchair_lift", "stretcher": "stretcher"}


class TripRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, trip_id: int) -> Row | None:
        return self.session.execute(text(f"{TRIP_SELECT} WHERE t.trip_id = :id"), {"id": trip_id}).one_or_none()

    def search(
        self, day_start: datetime | None, day_end: datetime | None, patient_id: int | None,
        patrol_car_id: int | None, status: str | None, kind: str | None, limit: int, offset: int,
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        if day_start is not None:
            where.append("coalesce(t.planned_pickup_at, t.requested_at) >= :s AND coalesce(t.planned_pickup_at, t.requested_at) < :e")
            params.update(s=day_start, e=day_end)
        for column, value in (("t.patient_id", patient_id), ("t.patrol_car_id", patrol_car_id),
                              ("t.status", status), ("t.kind", kind)):
            if value is not None:
                key = column.split(".")[1]
                where.append(f"{column} = :{key}")
                params[key] = value
        return fetch_page(self.session, TRIP_SELECT, where, params,
                          "coalesce(t.planned_pickup_at, t.requested_at), t.trip_id", limit, offset)

    def insert(self, values: Mapping[str, Any]) -> int:
        columns = list(values)
        return self.session.execute(
            text(f"INSERT INTO trip ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)}) RETURNING trip_id"),
            values,
        ).scalar_one()

    def update(self, trip_id: int, values: Mapping[str, Any], extra_set: Mapping[str, str] | None = None) -> bool:
        return update_row(self.session, "trip", "trip_id", trip_id, values, "trip_id", extra_set) is not None

    def eligible_cars(
        self, lon: float, lat: float, day_of_week: int, local_time: time, start: datetime, end: datetime,
        mobility_need: str,
    ) -> list[Row]:
        """GFR-008 for a pickup: cars scheduled in an area covering the pickup place at pickup time, not
        unavailable, carrying the equipment that the mobility need requires, with no home visit or trip
        in [start, end). Nearest first (straight line from the car's last position, else its depot)."""
        equipment = EQUIPMENT_FOR.get(mobility_need)
        needs_equipment = (
            "AND EXISTS (SELECT 1 FROM car_equipment ce JOIN equipment e ON e.equipment_id = ce.equipment_id "
            "            WHERE ce.patrol_car_id = c.patrol_car_id AND e.equipment_type = :equipment AND ce.status = 'ok' "
            "              AND ce.quantity > 0)" if equipment else ""
        )
        return list(
            self.session.execute(
                text(
                    "SELECT DISTINCT c.patrol_car_id, c.plate_number, c.status, "
                    "       ST_Distance(coalesce(c.current_geom, dl.geom)::geography, p.g::geography) AS meters "
                    "  FROM (SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) AS g) p "
                    "  JOIN area a ON ST_Covers(a.geom, p.g) "
                    "  JOIN patrol_schedule s ON s.area_id = a.area_id AND s.day_of_week = :dow "
                    "       AND s.start_time <= :t AND s.end_time > :t "
                    "  JOIN patrol_car c ON c.patrol_car_id = s.patrol_car_id "
                    "  LEFT JOIN location dl ON dl.location_id = c.depot_location_id "
                    " WHERE NOT EXISTS (SELECT 1 FROM resource_unavailability u WHERE u.patrol_car_id = c.patrol_car_id "
                    "                     AND tstzrange(u.starts_at, u.ends_at) && tstzrange(:s, :e)) "
                    "   AND NOT EXISTS (SELECT 1 FROM appointment ap WHERE ap.patrol_car_id = c.patrol_car_id "
                    "                     AND ap.status IN ('requested', 'confirmed') "
                    "                     AND tstzrange(ap.scheduled_start, ap.scheduled_end) && tstzrange(:s, :e)) "
                    "   AND NOT EXISTS (SELECT 1 FROM trip t WHERE t.patrol_car_id = c.patrol_car_id "
                    "                     AND t.status IN ('scheduled', 'en_route', 'picked_up') "
                    "                     AND tstzrange(t.planned_pickup_at, t.planned_arrival_at) && tstzrange(:s, :e)) "
                    f"  {needs_equipment} "
                    " ORDER BY meters, c.patrol_car_id"
                ),
                {"lon": lon, "lat": lat, "dow": day_of_week, "t": local_time, "s": start, "e": end, "equipment": equipment},
            ).all()
        )

    # ------------------------------------------------------------ notifications (RT-011) and plan log (SY-001)
    def user_of_patient(self, patient_id: int) -> int | None:
        return self.session.execute(
            text("SELECT user_id FROM app_user WHERE patient_id = :p AND is_active"), {"p": patient_id}
        ).scalar_one_or_none()

    def user_of_doctor(self, doctor_id: int) -> int | None:
        return self.session.execute(
            text("SELECT user_id FROM app_user WHERE doctor_id = :d AND is_active"), {"d": doctor_id}
        ).scalar_one_or_none()

    def notify(self, user_id: int | None, kind: str, payload: dict, appointment_id: int | None = None) -> int:
        """Write one notification; returns 1, or 0 when the person has no login."""
        if user_id is None:
            return 0
        self.session.execute(
            text(
                "INSERT INTO notification (recipient_user_id, appointment_id, kind, payload) "
                "VALUES (:u, :a, :k, CAST(:p AS jsonb))"
            ),
            {"u": user_id, "a": appointment_id, "k": kind, "p": json.dumps(payload, default=str)},
        )
        return 1

    def log_plan_change(self, trigger_type: str, trigger_ref: str, old_plan: dict | None, new_plan: dict,
                        approved_by: int | None) -> None:
        self.session.execute(
            text(
                "INSERT INTO plan_change_log (trigger_type, trigger_ref, old_plan, new_plan, approved_by) "
                "VALUES (:t, :r, CAST(:o AS jsonb), CAST(:n AS jsonb), :u)"
            ),
            {"t": trigger_type, "r": trigger_ref, "o": json.dumps(old_plan, default=str) if old_plan else None,
             "n": json.dumps(new_plan, default=str), "u": approved_by},
        )

    # ------------------------------------------------------------ urgent doctor (GFR-013)
    def get_alert(self, alert_id: int) -> Row | None:
        return self.session.execute(
            text(
                "SELECT alert_id, alert_type, patient_id, location_id, status, assigned_doctor_id, appointment_id "
                "FROM emergency_alert WHERE alert_id = :id FOR UPDATE"
            ),
            {"id": alert_id},
        ).one_or_none()

    def on_duty_doctors(self, day_of_week: int, local_time: time, start: datetime, end: datetime,
                        specialty_code: str | None) -> list[Row]:
        """Doctors whose weekly availability covers the local time, not unavailable in [start, end),
        with the ids of their active bookings in [start, end) (these would be moved)."""
        return list(
            self.session.execute(
                text(
                    "SELECT d.doctor_id, d.full_name, d.specialty_code, "
                    "       coalesce((SELECT array_agg(a.appointment_id ORDER BY a.scheduled_start) FROM appointment a "
                    "                  WHERE a.doctor_id = d.doctor_id AND a.status IN ('requested', 'confirmed') "
                    "                    AND tstzrange(a.scheduled_start, a.scheduled_end) && tstzrange(:s, :e)), "
                    "                '{}') AS bookings "
                    "  FROM doctor d "
                    " WHERE EXISTS (SELECT 1 FROM doctor_availability av WHERE av.doctor_id = d.doctor_id "
                    "                 AND av.day_of_week = :dow AND av.start_time <= :t AND av.end_time > :t) "
                    "   AND NOT EXISTS (SELECT 1 FROM resource_unavailability u WHERE u.doctor_id = d.doctor_id "
                    "                     AND tstzrange(u.starts_at, u.ends_at) && tstzrange(:s, :e)) "
                    "   AND (CAST(:spec AS text) IS NULL OR d.specialty_code = :spec) "
                    " ORDER BY d.doctor_id"
                ),
                {"dow": day_of_week, "t": local_time, "s": start, "e": end, "spec": specialty_code},
            ).all()
        )

    def assign_doctor(self, alert_id: int, doctor_id: int, appointment_id: int) -> None:
        self.session.execute(
            text(
                "UPDATE emergency_alert SET assigned_doctor_id = :d, doctor_assigned_at = now(), appointment_id = :a, "
                "status = 'resolved', updated_at = now() WHERE alert_id = :id"
            ),
            {"d": doctor_id, "a": appointment_id, "id": alert_id},
        )

    def db_now(self) -> datetime:
        return self.session.execute(text("SELECT now()")).scalar_one()
