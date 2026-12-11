"""PostgreSQL repository for `appointment`.

Requirements: GFR-011, GFR-009, ADM-001

Booking relies on the EXCLUDE constraints (doctor and car time ranges); map the
exclusion_violation (SQLSTATE 23P01) to 409 `booking_conflict`.
"""

from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class AppointmentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, appointment_id: int) -> Row | None:
        return self.session.execute(
            text(
                "SELECT appointment_id, patient_id, doctor_id, patrol_car_id, location_id, modality,"
                " scheduled_start, scheduled_end, scheduled_end >= now() AS not_ended, status"
                " FROM appointment WHERE appointment_id = :id"
            ),
            {"id": appointment_id},
        ).one_or_none()

    def video_links(self, appointment_ids: Collection[int]) -> dict[int, str]:
        """RD-002: the hospital system's video-call links of these appointments (only remote ones have one)."""
        if not appointment_ids:
            return {}
        rows = self.session.execute(
            text(
                "SELECT appointment_id, video_link FROM appointment"
                " WHERE appointment_id = ANY (:ids) AND video_link IS NOT NULL"
            ),
            {"ids": list(appointment_ids)},
        )
        return {row.appointment_id: row.video_link for row in rows}

    def doctor_has_patient(self, doctor_id: int, patient_id: int) -> bool:
        """SY-002 row rule: a doctor sees the records of patients they have appointments with or treated."""
        return bool(
            self.session.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM appointment WHERE doctor_id = :doctor_id AND patient_id = :patient_id"
                    "               AND status <> 'cancelled')"
                    " OR EXISTS (SELECT 1 FROM diagnosis WHERE doctor_id = :doctor_id AND patient_id = :patient_id)"
                ),
                {"doctor_id": doctor_id, "patient_id": patient_id},
            ).scalar_one()
        )

    def insert(self, values: Mapping[str, Any]) -> Row:
        raise NotImplementedError

    def list_for_day(self, start: datetime, end: datetime, area_id: int | None) -> list[Row]:
        raise NotImplementedError

    def overlapping(self, resource_column: str, resource_id: int, start: datetime, end: datetime) -> list[Row]:
        raise NotImplementedError
