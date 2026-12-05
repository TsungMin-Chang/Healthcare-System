"""PostgreSQL repository for `resource_unavailability`.

Requirements: RT-008, RT-009, GFR-009
"""

from datetime import datetime

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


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
