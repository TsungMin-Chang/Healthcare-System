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
