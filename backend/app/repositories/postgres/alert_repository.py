"""PostgreSQL repository for `emergency_alert`, `dispatch`.

Requirements: RT-005, RT-006, GFR-013
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, insert_row

ALERT_SELECT = """
SELECT e.alert_id, e.patient_id, e.urgency_level, e.description, e.raised_by, e.reported_at, e.status,
       e.source, e.caller_name, e.caller_relationship, e.appointment_id, e.assigned_doctor_id,
       e.doctor_assigned_at, e.updated_at,
       l.location_id, l.address, l.location_type, ST_AsGeoJSON(l.geom)::json AS geometry,
       l.updated_at AS location_updated_at
  FROM emergency_alert AS e
  JOIN location AS l ON l.location_id = e.location_id"""

DISPATCH_SELECT = """
SELECT d.dispatch_id, d.alert_id, d.patrol_car_id, d.proposal_rank, d.est_minutes::float AS est_minutes, d.status,
       d.proposed_at, d.confirmed_by, d.confirmed_at, d.acknowledged_at,
       p.plate_number, p.status AS car_status
  FROM dispatch AS d
  JOIN patrol_car AS p ON p.patrol_car_id = d.patrol_car_id"""


class AlertRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, alert_id: int, *, for_update: bool = False) -> Row | None:
        lock = " FOR UPDATE OF e" if for_update else ""
        return self.session.execute(
            text(f"{ALERT_SELECT} WHERE e.alert_id = :id{lock}"), {"id": alert_id}
        ).one_or_none()

    def create(self, values: Mapping[str, Any]) -> int:
        return insert_row(self.session, "emergency_alert", values, "alert_id").alert_id

    def update(self, alert_id: int, values: Mapping[str, Any]) -> None:
        assignments = ", ".join(f"{column} = :{column}" for column in values)
        self.session.execute(
            text(f"UPDATE emergency_alert SET {assignments}, updated_at = now() WHERE alert_id = :_id"),
            {**values, "_id": alert_id},
        )

    def search(
        self, status: str | None, urgency_level: int | None, limit: int, offset: int,
        *, visible_to_doctor: tuple[int, int] | None = None,
    ) -> tuple[list[Row], int]:
        """`visible_to_doctor` = (user_id, doctor_id): alerts the doctor raised, or for their patients."""
        where, params = [], {}
        if status is not None:
            where.append("e.status = :status")
            params["status"] = status
        if urgency_level is not None:
            where.append("e.urgency_level = :urgency_level")
            params["urgency_level"] = urgency_level
        if visible_to_doctor is not None:
            where.append(
                "(e.raised_by = :user_id OR EXISTS (SELECT 1 FROM appointment a "
                "WHERE a.patient_id = e.patient_id AND a.doctor_id = :doctor_id))"
            )
            params["user_id"], params["doctor_id"] = visible_to_doctor
        return fetch_page(self.session, ALERT_SELECT, where, params,
                          "e.urgency_level, e.reported_at DESC, e.alert_id", limit, offset)

    def doctor_may_see(self, alert_id: int, user_id: int, doctor_id: int) -> bool:
        return self.session.execute(text("""
            SELECT EXISTS (SELECT 1 FROM emergency_alert e WHERE e.alert_id = :id AND (e.raised_by = :user_id
                OR EXISTS (SELECT 1 FROM appointment a WHERE a.patient_id = e.patient_id AND a.doctor_id = :doctor_id)))
        """), {"id": alert_id, "user_id": user_id, "doctor_id": doctor_id}).scalar_one()

    def assign_doctor(self, alert_id: int, doctor_id: int, appointment_id: int) -> None:
        """GFR-013: the attending doctor and the urgent appointment; the car is on its way."""
        self.session.execute(text("""
            UPDATE emergency_alert
               SET assigned_doctor_id = :d, doctor_assigned_at = now(), appointment_id = :a,
                   status = 'dispatched', updated_at = now()
             WHERE alert_id = :id
        """), {"d": doctor_id, "a": appointment_id, "id": alert_id})

    # ------------------------------------------------------------ dispatch (RT-006)
    def dispatch(self, dispatch_id: int, *, for_update: bool = False) -> Row | None:
        lock = " FOR UPDATE OF d" if for_update else ""
        return self.session.execute(text(f"{DISPATCH_SELECT} WHERE d.dispatch_id = :id{lock}"),
                                    {"id": dispatch_id}).one_or_none()

    def dispatches(self, alert_id: int) -> list[Row]:
        return list(self.session.execute(
            text(f"{DISPATCH_SELECT} WHERE d.alert_id = :a ORDER BY d.proposed_at DESC, d.proposal_rank"),
            {"a": alert_id}).all())

    def drop_open_proposals(self, alert_id: int) -> None:
        """New proposals replace the ones still waiting for the administrator."""
        self.session.execute(text("DELETE FROM dispatch WHERE alert_id = :a AND status = 'proposed'"), {"a": alert_id})

    def add_dispatch(self, alert_id: int, patrol_car_id: int, rank: int, est_minutes: float) -> int:
        return self.session.execute(text("""
            INSERT INTO dispatch (alert_id, patrol_car_id, proposal_rank, est_minutes)
            VALUES (:a, :c, :r, :m) RETURNING dispatch_id
        """), {"a": alert_id, "c": patrol_car_id, "r": rank, "m": est_minutes}).scalar_one()

    def update_dispatch(self, dispatch_id: int, values: Mapping[str, Any]) -> None:
        assignments = ", ".join(f"{column} = :{column}" for column in values)
        self.session.execute(
            text(f"UPDATE dispatch SET {assignments}, updated_at = now() WHERE dispatch_id = :_id"),
            {**values, "_id": dispatch_id},
        )

    def reject_other_proposals(self, alert_id: int, dispatch_id: int) -> None:
        self.session.execute(text("""
            UPDATE dispatch SET status = 'rejected', updated_at = now()
             WHERE alert_id = :a AND dispatch_id <> :d AND status = 'proposed'
        """), {"a": alert_id, "d": dispatch_id})

    def confirmed_dispatch(self, alert_id: int) -> Row | None:
        """The car on its way to the alert (confirmed or acknowledged), if any."""
        return self.session.execute(text(
            f"{DISPATCH_SELECT} WHERE d.alert_id = :a AND d.status IN ('confirmed', 'acknowledged') "
            "ORDER BY d.confirmed_at DESC LIMIT 1"), {"a": alert_id}).one_or_none()

    def dispatch_candidates(self, alert_id: int, lon: float, lat: float, limit: int) -> list[Row]:
        """RT-006 candidates, nearest first by straight line (`<->`, a prefilter before road times):
        not unavailable (status or a window now), crew on shift now, not on another emergency."""
        return list(self.session.execute(text("""
            SELECT p.patrol_car_id, p.plate_number, p.status,
                   ST_X(coalesce(p.current_geom, l.geom)) AS lon, ST_Y(coalesce(p.current_geom, l.geom)) AS lat,
                   ST_Distance(coalesce(p.current_geom, l.geom)::geography,
                               ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) AS meters
              FROM patrol_car AS p
              LEFT JOIN location AS l ON l.location_id = p.depot_location_id
             WHERE p.status <> 'unavailable' AND coalesce(p.current_geom, l.geom) IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM resource_unavailability AS u
                                WHERE u.patrol_car_id = p.patrol_car_id AND u.starts_at <= now() AND u.ends_at > now())
               AND EXISTS (SELECT 1 FROM car_crew_assignment AS shift
                             JOIN crew_member AS c ON c.crew_member_id = shift.crew_member_id AND c.status = 'active'
                            WHERE shift.patrol_car_id = p.patrol_car_id
                              AND shift.shift_start <= now() AND shift.shift_end > now()
                              AND NOT EXISTS (SELECT 1 FROM resource_unavailability AS u
                                               WHERE u.crew_member_id = c.crew_member_id
                                                 AND u.starts_at <= now() AND u.ends_at > now()))
               AND NOT EXISTS (SELECT 1 FROM dispatch AS busy
                                 JOIN emergency_alert AS other ON other.alert_id = busy.alert_id
                                WHERE busy.patrol_car_id = p.patrol_car_id AND busy.alert_id <> :a
                                  AND busy.status IN ('confirmed', 'acknowledged')
                                  AND other.status IN ('open', 'dispatched'))
             ORDER BY coalesce(p.current_geom, l.geom) <-> ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)
             LIMIT :n
        """), {"a": alert_id, "lon": lon, "lat": lat, "n": limit}).all())

    def contact_phone(self, patient_id: int) -> str | None:
        """Phone the crew may call: the patient's, else the emergency contact's (RT-006 minimum data)."""
        return self.session.execute(text("""
            SELECT coalesce(nullif(p.phone, ''), nullif(p.emergency_contact_phone, '')) FROM patient p
             WHERE p.patient_id = :p
        """), {"p": patient_id}).scalar_one_or_none()
