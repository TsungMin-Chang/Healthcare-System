"""PostgreSQL repository for `resource_unavailability`.

Requirements: RT-008, RT-009, GFR-009

Each row names exactly one resource (doctor, patrol car or crew member; a CHECK with
`num_nonnulls(...) = 1` enforces it) and a time window [starts_at, ends_at).
"""

from datetime import datetime

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, get_row

RESOURCE_COLUMNS = {"doctor": "doctor_id", "patrol_car": "patrol_car_id", "crew_member": "crew_member_id"}

# resource_type / resource_id are computed from whichever of the three columns is set.
UNAVAILABILITY_SELECT = """
SELECT unavailability_id,
       CASE WHEN doctor_id IS NOT NULL THEN 'doctor'
            WHEN patrol_car_id IS NOT NULL THEN 'patrol_car' ELSE 'crew_member' END AS resource_type,
       coalesce(doctor_id, patrol_car_id, crew_member_id) AS resource_id,
       starts_at, ends_at, reason, created_by, updated_at
  FROM resource_unavailability"""

ACTIVE = "('requested', 'confirmed')"


class UnavailabilityRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def active_for(self, resource_column: str, resource_id: int, start: datetime, end: datetime) -> list[Row]:
        """Unavailability windows of a doctor, car or crew member that overlap [start, end) (RT-009, GFR-009)."""
        assert resource_column in ("doctor_id", "patrol_car_id", "crew_member_id")
        return list(
            self.session.execute(
                text(
                    f"SELECT unavailability_id, starts_at, ends_at, reason FROM resource_unavailability "
                    f"WHERE {resource_column} = :rid AND tstzrange(starts_at, ends_at) && tstzrange(:s, :e) "
                    "ORDER BY starts_at"
                ),
                {"rid": resource_id, "s": start, "e": end},
            ).all()
        )

    def create(self, resource_type: str, resource_id: int, start: datetime, end: datetime, reason: str,
               created_by: int) -> int:
        column = RESOURCE_COLUMNS[resource_type]
        return self.session.execute(
            text(f"INSERT INTO resource_unavailability ({column}, starts_at, ends_at, reason, created_by) "
                 "VALUES (:rid, :s, :e, :reason, :by) RETURNING unavailability_id"),
            {"rid": resource_id, "s": start, "e": end, "reason": reason, "by": created_by},
        ).scalar_one()

    def get(self, unavailability_id: int) -> Row | None:
        return get_row(self.session, UNAVAILABILITY_SELECT, "unavailability_id", unavailability_id)

    def delete(self, unavailability_id: int) -> bool:
        return self.session.execute(
            text("DELETE FROM resource_unavailability WHERE unavailability_id = :id"), {"id": unavailability_id}
        ).rowcount > 0

    def search(self, resource_type: str | None, resource_id: int | None, active_at: datetime | None,
               limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if resource_type is not None:
            where.append(f"{RESOURCE_COLUMNS[resource_type]} IS NOT NULL")
        if resource_id is not None:
            where.append("coalesce(doctor_id, patrol_car_id, crew_member_id) = :rid")
            params["rid"] = resource_id
        if active_at is not None:
            where.append("starts_at <= :at AND ends_at > :at")
            params["at"] = active_at
        return fetch_page(self.session, UNAVAILABILITY_SELECT, where, params, "starts_at, unavailability_id", limit, offset)

    def affected_appointments(self, resource_type: str, resource_id: int, start: datetime, end: datetime) -> list[Row]:
        """Active appointments that need the resource during [start, end).

        Doctor and car: their own appointments. Crew member: appointments of the cars they have a
        shift on, where the shift and the appointment both overlap the window.
        """
        if resource_type == "crew_member":
            condition = """EXISTS (SELECT 1 FROM car_crew_assignment AS shift
                                    WHERE shift.crew_member_id = :rid AND shift.patrol_car_id = a.patrol_car_id
                                      AND tstzrange(shift.shift_start, shift.shift_end)
                                          && tstzrange(a.scheduled_start, a.scheduled_end))"""
        else:
            condition = f"a.{RESOURCE_COLUMNS[resource_type]} = :rid"
        return list(self.session.execute(
            text(f"""
                SELECT a.appointment_id, a.patient_id, a.doctor_id, a.patrol_car_id, a.location_id, a.slot_id,
                       a.modality, a.scheduled_start, a.scheduled_end, a.status
                  FROM appointment AS a
                 WHERE {condition}
                   AND a.status IN {ACTIVE}
                   AND tstzrange(a.scheduled_start, a.scheduled_end) && tstzrange(:s, :e)
                 ORDER BY a.scheduled_start, a.appointment_id
            """),
            {"rid": resource_id, "s": start, "e": end},
        ).all())

    def car_unavailable_visits(self, patrol_car_id: int | None) -> list[Row]:
        """RT-010: active, future visits whose car has an unavailability window overlapping them."""
        return list(self.session.execute(
            text(f"""
                SELECT DISTINCT a.appointment_id, a.patient_id, a.doctor_id, a.patrol_car_id, a.location_id,
                       a.slot_id, a.modality, a.scheduled_start, a.scheduled_end, a.status
                  FROM appointment AS a
                  JOIN resource_unavailability AS u
                    ON u.patrol_car_id = a.patrol_car_id
                   AND tstzrange(u.starts_at, u.ends_at) && tstzrange(a.scheduled_start, a.scheduled_end)
                 WHERE a.status IN {ACTIVE}
                   AND a.scheduled_end > now()
                   AND (CAST(:car AS int) IS NULL OR a.patrol_car_id = :car)
                 ORDER BY a.scheduled_start, a.appointment_id
            """),
            {"car": patrol_car_id},
        ).all())

    def car_has_active_window(self, patrol_car_id: int, at: datetime) -> bool:
        return self.session.execute(
            text("SELECT EXISTS (SELECT 1 FROM resource_unavailability "
                 "WHERE patrol_car_id = :car AND starts_at <= :at AND ends_at > :at)"),
            {"car": patrol_car_id, "at": at},
        ).scalar_one()
