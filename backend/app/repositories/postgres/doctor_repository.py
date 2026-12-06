"""PostgreSQL repository for `doctor`, `specialty`, `doctor_availability`, `doctor_slot`.

Requirements: ADM-002, GFR-001, GFR-007

`doctor_slot` rows are generated for the next 14 days from `doctor_availability` (worker
job).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import delete_row, fetch_page, get_row, insert_row, update_row

DOCTOR_COLUMNS = (
    "doctor_id, full_name, license_no, specialty_code, phone, email, clinic_id, practice_area_id, updated_at"
)
SPECIALTY_COLUMNS = "specialty_code, name, required_equipment_type, updated_at"
AVAILABILITY_COLUMNS = "availability_id, doctor_id, day_of_week, start_time, end_time, slot_type, updated_at"


class DoctorRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ doctors
    def get(self, doctor_id: int) -> Row | None:
        return get_row(self.session, f"SELECT {DOCTOR_COLUMNS} FROM doctor", "doctor_id", doctor_id)

    def search(
        self,
        specialty_code: str | None,
        clinic_id: int | None,
        practice_area_id: int | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        for column, value in (
            ("specialty_code", specialty_code),
            ("clinic_id", clinic_id),
            ("practice_area_id", practice_area_id),
        ):
            if value is not None:
                where.append(f"{column} = :{column}")
                params[column] = value
        return fetch_page(self.session, f"SELECT {DOCTOR_COLUMNS} FROM doctor", where, params, "doctor_id", limit, offset)

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "doctor", values, DOCTOR_COLUMNS)

    def update(self, doctor_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "doctor", "doctor_id", doctor_id, values, DOCTOR_COLUMNS)

    # ------------------------------------------------------------ specialties
    def list_specialties(self) -> list[Row]:
        return list(self.session.execute(text(f"SELECT {SPECIALTY_COLUMNS} FROM specialty ORDER BY specialty_code")).all())

    def create_specialty(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "specialty", values, SPECIALTY_COLUMNS)

    # ------------------------------------------------------------ weekly availability
    def list_availabilities(self, doctor_id: int) -> list[Row]:
        return list(
            self.session.execute(
                text(
                    f"SELECT {AVAILABILITY_COLUMNS} FROM doctor_availability WHERE doctor_id = :d "
                    "ORDER BY day_of_week, start_time"
                ),
                {"d": doctor_id},
            ).all()
        )

    def availability_overlaps(self, doctor_id: int, day_of_week: int, start_time: Any, end_time: Any) -> bool:
        return self.session.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM doctor_availability WHERE doctor_id = :d AND day_of_week = :dow "
                "AND start_time < :end_time AND end_time > :start_time)"
            ),
            {"d": doctor_id, "dow": day_of_week, "start_time": start_time, "end_time": end_time},
        ).scalar_one()

    def add_availability(self, doctor_id: int, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "doctor_availability", {**values, "doctor_id": doctor_id}, AVAILABILITY_COLUMNS)

    def delete_availability(self, doctor_id: int, availability_id: int) -> bool:
        return delete_row(
            self.session, "doctor_availability", "availability_id", availability_id, "doctor_id = :d", d=doctor_id
        )

    # ------------------------------------------------------------ slots
    def slots(self, doctor_id: int, starts_from: datetime, starts_before: datetime, free_only: bool) -> list[Row]:
        """The doctor's slots in the window, with `is_free` = no requested/confirmed appointment uses it
        and no unavailability window overlaps it (GFR-009)."""
        rows = self.session.execute(
            text(
                "SELECT s.slot_id, s.doctor_id, s.starts_at, s.ends_at, s.slot_type, "
                "       NOT EXISTS (SELECT 1 FROM appointment a WHERE a.doctor_id = s.doctor_id "
                "                     AND a.status IN ('requested', 'confirmed') "
                "                     AND tstzrange(a.scheduled_start, a.scheduled_end) && tstzrange(s.starts_at, s.ends_at)) "
                "   AND NOT EXISTS (SELECT 1 FROM resource_unavailability u WHERE u.doctor_id = s.doctor_id "
                "                     AND tstzrange(u.starts_at, u.ends_at) && tstzrange(s.starts_at, s.ends_at)) AS is_free "
                "  FROM doctor_slot s "
                " WHERE s.doctor_id = :d AND s.starts_at >= :f AND s.starts_at < :b ORDER BY s.starts_at"
            ),
            {"d": doctor_id, "f": starts_from, "b": starts_before},
        ).all()
        return [r for r in rows if r.is_free] if free_only else list(rows)

    def get_slot(self, slot_id: int) -> Row | None:
        return self.session.execute(
            text("SELECT slot_id, doctor_id, starts_at, ends_at, slot_type FROM doctor_slot WHERE slot_id = :id"),
            {"id": slot_id},
        ).one_or_none()

    def get_visit_slot(self, slot_id: int) -> Row | None:
        return self.session.execute(text("""
            SELECT s.slot_id, s.doctor_id, s.starts_at, s.ends_at, sp.required_equipment_type
            FROM doctor_slot AS s
            JOIN doctor AS d ON d.doctor_id = s.doctor_id
            JOIN specialty AS sp ON sp.specialty_code = d.specialty_code
            WHERE s.slot_id = :id
        """), {"id": slot_id}).one_or_none()

    def free_slots(self, doctor_id: int, starts_from: datetime, starts_before: datetime) -> list[Row]:
        return self.slots(doctor_id, starts_from, starts_before, free_only=True)
