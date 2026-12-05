"""PostgreSQL repository for `crew_member`, `car_crew_assignment`.

Requirements: ADM-002, ADM-001, GFR-008

The EXCLUDE constraint on `car_crew_assignment` rejects overlapping shifts (map to 409
`shift_overlap`).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import delete_row, fetch_page, get_row, insert_row, update_row

CREW_COLUMNS = "crew_member_id, full_name, role, license_no, phone, status, updated_at"
ASSIGNMENT_COLUMNS = "assignment_id, patrol_car_id, crew_member_id, shift_start, shift_end, updated_at"


class CrewRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ crew members
    def get(self, crew_member_id: int) -> Row | None:
        return get_row(self.session, f"SELECT {CREW_COLUMNS} FROM crew_member", "crew_member_id", crew_member_id)

    def search(self, role: str | None, status: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        for column, value in (("role", role), ("status", status)):
            if value:
                where.append(f"{column} = :{column}")
                params[column] = value
        return fetch_page(
            self.session, f"SELECT {CREW_COLUMNS} FROM crew_member", where, params, "crew_member_id", limit, offset
        )

    def create(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "crew_member", values, CREW_COLUMNS)

    def update(self, crew_member_id: int, values: Mapping[str, Any]) -> Row | None:
        return update_row(self.session, "crew_member", "crew_member_id", crew_member_id, values, CREW_COLUMNS)

    # ------------------------------------------------------------ shifts (car_crew_assignment)
    def search_assignments(
        self,
        patrol_car_id: int | None,
        crew_member_id: int | None,
        day_start: datetime | None,
        day_end: datetime | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        for column, value in (("patrol_car_id", patrol_car_id), ("crew_member_id", crew_member_id)):
            if value is not None:
                where.append(f"{column} = :{column}")
                params[column] = value
        if day_start is not None and day_end is not None:
            where.append("tstzrange(shift_start, shift_end) && tstzrange(:day_start, :day_end)")
            params.update(day_start=day_start, day_end=day_end)
        return fetch_page(
            self.session,
            f"SELECT {ASSIGNMENT_COLUMNS} FROM car_crew_assignment",
            where,
            params,
            "shift_start, patrol_car_id",
            limit,
            offset,
        )

    def create_assignment(self, values: Mapping[str, Any]) -> Row:
        return insert_row(self.session, "car_crew_assignment", values, ASSIGNMENT_COLUMNS)

    def delete_assignment(self, assignment_id: int) -> bool:
        return delete_row(self.session, "car_crew_assignment", "assignment_id", assignment_id)

    def crew_on_shift(self, patrol_car_id: int, at: datetime) -> list[Row]:
        """Crew members whose shift on the car covers `at` (ADM-001, GFR-008)."""
        return list(
            self.session.execute(
                text(
                    "SELECT m.crew_member_id, m.full_name, m.role FROM car_crew_assignment a "
                    "  JOIN crew_member m ON m.crew_member_id = a.crew_member_id "
                    " WHERE a.patrol_car_id = :car AND a.shift_start <= :at AND a.shift_end > :at "
                    " ORDER BY m.crew_member_id"
                ),
                {"car": patrol_car_id, "at": at},
            ).all()
        )

    def works_on_car(self, crew_member_id: int, patrol_car_id: int, start: datetime, end: datetime) -> bool:
        """True when the crew member has a shift on the car that overlaps [start, end)."""
        return self.session.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM car_crew_assignment WHERE crew_member_id = :m AND patrol_car_id = :c "
                "AND tstzrange(shift_start, shift_end) && tstzrange(:s, :e))"
            ),
            {"m": crew_member_id, "c": patrol_car_id, "s": start, "e": end},
        ).scalar_one()
