"""The real-time plan change log (SY-001).

Every real-time plan change (a new route version after traffic, a dispatch inserted for an alert,
a reassignment after a car or doctor becomes unavailable, a manual edit) is applied and logged
in one transaction. The real-time services call `PlanChangeLog.record(...)` after writing the new
plan and before they commit:

    new_route = routes.save_version(...)
    PlanChangeLog(session).record(PlanTrigger.traffic, f"traffic_event:{event_id}",
                                  old_plan=old_route_snapshot, new_plan=new_route_snapshot,
                                  approved_by=None)  # None = automatic recalculation
    session.commit()

Snapshots are plain JSON objects; the convention is
`{"route_id": ..., "patrol_car_id": ..., "version": ..., "stops": [{"appointment_id": ..., "eta": ...}, ...]}`.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.repositories.postgres.plan_change_repository import PlanChangeRepository
from app.schemas.common import Page
from app.schemas.enums import PlanTrigger
from app.schemas.realtime import PlanChangeFilter, PlanChangeRead


class PlanChangeLog:
    def __init__(self, session: Session) -> None:
        self._changes = PlanChangeRepository(session)

    def record(
        self,
        trigger: PlanTrigger,
        trigger_ref: str | None,
        *,
        old_plan: dict[str, Any] | None,
        new_plan: dict[str, Any],
        approved_by: int | None,
    ) -> int:
        """Append the log row in the caller's transaction (the caller commits). Returns change_id."""
        return self._changes.append(trigger.value, trigger_ref, old_plan, new_plan, approved_by)

    def list(self, filters: PlanChangeFilter) -> Page[PlanChangeRead]:
        rows, total = self._changes.search(
            trigger_type=filters.trigger_type.value if filters.trigger_type else None,
            changed_from=filters.changed_from,
            changed_before=filters.changed_before,
            limit=filters.limit,
            offset=filters.offset,
        )
        return Page[PlanChangeRead](
            items=[PlanChangeRead.model_validate(row) for row in rows],
            total=total,
            limit=filters.limit,
            offset=filters.offset,
        )

    def get(self, change_id: int) -> PlanChangeRead:
        row = self._changes.get(change_id)
        if row is None:
            raise NotFound("Plan change", change_id)
        return PlanChangeRead.model_validate(row)
