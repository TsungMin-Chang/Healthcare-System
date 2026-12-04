"""Real-time adjustment (RT-001 ... RT-013) and the plan change log (SY-001).

Every plan change (new route version, reassignment, dispatch insertion) is applied and
logged in `plan_change_log` in the same transaction, with
`app.services.plan_change_service.PlanChangeLog.record` (SY-001).
"""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.schemas.realtime import (
    DispatchRead,
    DispatchUpdate,
    DispatchUpdateRead,
    ReassignmentCreate,
    ReassignmentRead,
    ResourceUnavailabilityCreate,
    ResourceUnavailabilityCreated,
    TrafficEventCreate,
    TrafficEventRead,
)


class RealtimeService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def report_traffic_event(self, body: TrafficEventCreate, principal: Principal) -> TrafficEventRead:
        """RT-002, then RT-003 for active routes whose ETA grows >= 5 min or 20 %."""
        raise NotImplementedError

    def propose_dispatches(self, alert_id: int, max_candidates: int) -> list[DispatchRead]:
        """RT-006: available, on-shift cars ranked by SD-005 road travel time."""
        raise NotImplementedError

    def update_dispatch(self, dispatch_id: int, body: DispatchUpdate, principal: Principal) -> DispatchUpdateRead:
        """RT-006 / RT-007: confirm -> new route version with the alert first, delays, SY-001 log."""
        raise NotImplementedError

    def mark_unavailable(self, body: ResourceUnavailabilityCreate, principal: Principal) -> ResourceUnavailabilityCreated:
        """RT-008 / RT-009: store the window, list affected appointments, notify / propose reassignment."""
        raise NotImplementedError

    def reassign(self, body: ReassignmentCreate, principal: Principal) -> ReassignmentRead:
        """RT-010: move the visit, new route versions for both cars, notify crew, SY-001 log."""
        raise NotImplementedError
