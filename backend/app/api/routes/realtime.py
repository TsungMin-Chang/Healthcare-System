"""Real-time controller (RT-001 ... RT-013) and the plan change log (SY-001)."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, D, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.errors import NotImplementedYet, problem_responses
from app.schemas.common import Page, PathId
from app.schemas.realtime import (
    CrewDispatchRead,
    DispatchProposalCreate,
    DispatchRead,
    DispatchUpdate,
    DispatchUpdateRead,
    EmergencyAlertCreate,
    EmergencyAlertFilter,
    EmergencyAlertRead,
    EmergencyAlertUpdate,
    EmergencyContactRead,
    NotificationFilter,
    NotificationRead,
    NotificationUpdate,
    PatrolCarPositionCollection,
    PatrolCarPositionUpdate,
    PlanChangeFilter,
    PlanChangeRead,
    ReassignmentCreate,
    ReassignmentProposal,
    ReassignmentProposalFilter,
    ReassignmentRead,
    ResourceUnavailabilityCreate,
    ResourceUnavailabilityCreated,
    ResourceUnavailabilityFilter,
    ResourceUnavailabilityRead,
    RouteRecalculationCreate,
    RouteRecalculationRead,
    TrafficEventCreate,
    TrafficEventFilter,
    TrafficEventRead,
    TrafficEventUpdate,
    TrafficFeedRefreshRead,
    TrafficFeedStatus,
    TrafficImpactCollection,
)
from app.services.emergency_service import EmergencyService

router = APIRouter(tags=["Real-time"], responses=PROTECTED_RESPONSES)


# ---------------------------------------------------------------- traffic
@router.get("/traffic-events", dependencies=[allow(A, C)])
def list_traffic_events(filters: Annotated[TrafficEventFilter, Query()]) -> Page[TrafficEventRead]:
    """List manual, TDX and simulated traffic events, active ones by default. (RT-002, RT-004)"""
    raise NotImplementedYet()


@router.post("/traffic-events", status_code=status.HTTP_201_CREATED, dependencies=[allow(A, C)])
def report_traffic_event(body: TrafficEventCreate) -> TrafficEventRead:
    """Mark a road segment blocked or slow, with a reason and expected end. (RT-002, RT-003)

    Saves a `traffic_event` (source `manual`) and triggers re-routing of affected active
    routes (RT-003).
    """
    raise NotImplementedYet()


@router.get("/traffic-events/{traffic_event_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def get_traffic_event(traffic_event_id: PathId) -> TrafficEventRead:
    """Get one traffic event. (RT-002)"""
    raise NotImplementedYet()


@router.patch("/traffic-events/{traffic_event_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def update_traffic_event(traffic_event_id: PathId, body: TrafficEventUpdate) -> TrafficEventRead:
    """Update or clear a traffic event (set `ends_at`). (RT-002, RT-003)"""
    raise NotImplementedYet()


@router.get("/traffic-impacts", dependencies=[allow(A, C)])
def get_traffic_impacts() -> TrafficImpactCollection:
    """Map layer of active disruptions and the routes, cars and visits they affect. (RT-004, SD-004)

    `ST_Intersects(traffic_event.geom, route.geom)` over active events and active routes.
    """
    raise NotImplementedYet()


@router.get("/traffic-feed/status", dependencies=[allow(A)])
def get_traffic_feed_status() -> TrafficFeedStatus:
    """Freshness of the live traffic feed (TDX or simulated) that updates edge costs. (RT-001)"""
    raise NotImplementedYet()


@router.post("/traffic-feed/refreshes", status_code=status.HTTP_202_ACCEPTED, dependencies=[allow(A)])
def refresh_traffic_feed() -> TrafficFeedRefreshRead:
    """Fetch live traffic now instead of waiting for the 5-minute job. (RT-001)"""
    raise NotImplementedYet()


@router.post(
    "/routes/{route_id}/recalculations",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(A, C)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def recalculate_route(route_id: PathId, body: RouteRecalculationCreate) -> RouteRecalculationRead:
    """Recalculate the remaining route with current costs; saves a new route version. (RT-003, SY-001)

    Runs automatically when the ETA grows by >= 5 minutes or 20 % after a traffic update.
    """
    raise NotImplementedYet()


# ---------------------------------------------------------------- emergency alerts and dispatch
@router.get("/emergency-contact", dependencies=[allow()])
def get_emergency_contact(db: DbSession, settings: AppSettings) -> EmergencyContactRead:
    """The phone number patients call in an emergency; shown in the patient view instead of an alert form. (RT-005)"""
    return EmergencyService(db, settings).contact()


@router.post("/emergency-alerts", status_code=status.HTTP_201_CREATED, dependencies=[allow(D, A)], responses=NOT_FOUND)
def raise_emergency_alert(
    body: EmergencyAlertCreate, user: CurrentUser, db: DbSession, settings: AppSettings,
) -> EmergencyAlertRead:
    """Raise an urgent alert with urgency 1-3, the patient's location and a description. (RT-005)

    Patients report emergencies by phone: the administrator enters them with `source: phone`,
    the caller's name and relationship. A doctor's alert has `source: doctor`.
    """
    return EmergencyService(db, settings).raise_alert(body, user)


@router.get("/emergency-alerts", dependencies=[allow(A, D)])
def list_emergency_alerts(
    filters: Annotated[EmergencyAlertFilter, Query()], user: CurrentUser, db: DbSession, settings: AppSettings,
) -> Page[EmergencyAlertRead]:
    """List alerts by status and urgency, most urgent first. Doctors see alerts they raised or for their patients. (RT-005, RT-006)"""
    return EmergencyService(db, settings).list_alerts(filters, user)


@router.get("/emergency-alerts/{alert_id}", dependencies=[allow(A, D, P)], responses=NOT_FOUND)
def get_emergency_alert(alert_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings) -> EmergencyAlertRead:
    """Get one alert. A patient sees only their own alerts. (RT-005)"""
    return EmergencyService(db, settings).get_alert(alert_id, user)


@router.patch("/emergency-alerts/{alert_id}", dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def update_emergency_alert(
    alert_id: PathId, body: EmergencyAlertUpdate, user: CurrentUser, db: DbSession, settings: AppSettings,
) -> EmergencyAlertRead:
    """Resolve, cancel or re-grade an open alert. (RT-005)"""
    return EmergencyService(db, settings).update_alert(alert_id, body, user)


@router.post(
    "/emergency-alerts/{alert_id}/dispatches",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(A)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def propose_dispatches(alert_id: PathId, body: DispatchProposalCreate) -> list[DispatchRead]:
    """Propose the available cars with the shortest road travel time to the patient. (RT-006, SD-005)

    Candidates are available, on shift and not unavailable (RT-009), prefiltered with
    `ST_DWithin` / `<->`, then ranked by SD-005 travel time.
    """
    raise NotImplementedYet()


@router.get("/emergency-alerts/{alert_id}/dispatches", dependencies=[allow(A)], responses=NOT_FOUND)
def list_dispatches(alert_id: PathId) -> list[DispatchRead]:
    """Dispatch proposals and decisions for an alert. (RT-006)"""
    raise NotImplementedYet()


@router.get("/dispatches/{dispatch_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def get_dispatch(dispatch_id: PathId) -> CrewDispatchRead:
    """Crew view of a dispatch: route and the minimum patient information (location, urgency, contact). (RT-006)"""
    raise NotImplementedYet()


@router.patch("/dispatches/{dispatch_id}", dependencies=[allow(A, C)], responses=NOT_FOUND_OR_CONFLICT)
def update_dispatch(dispatch_id: PathId, body: DispatchUpdate) -> DispatchUpdateRead:
    """Admin confirms/rejects a proposal; crew acknowledges/completes it. (RT-006, RT-007, SY-001)

    Confirming inserts the alert into the car's route as a new version (reason `emergency`),
    reorders the remaining visits by urgency then distance, and reports delayed visits (RT-007).
    """
    raise NotImplementedYet()


# ---------------------------------------------------------------- unavailability and reassignment
@router.post(
    "/resource-unavailabilities",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(D, A)],
    responses=NOT_FOUND,
)
def mark_unavailable(body: ResourceUnavailabilityCreate) -> ResourceUnavailabilityCreated:
    """Mark a doctor (self) or a patrol car / crew member (admin) unavailable for a window. (RT-008, RT-009)

    Returns the affected appointments. Doctor unavailability notifies patients with
    alternatives (RT-012); car unavailability triggers reassignment proposals (RT-010).
    """
    raise NotImplementedYet()


@router.get("/resource-unavailabilities", dependencies=[allow(D, A)])
def list_unavailabilities(filters: Annotated[ResourceUnavailabilityFilter, Query()]) -> Page[ResourceUnavailabilityRead]:
    """List unavailability windows by resource and time. (RT-008, RT-009)"""
    raise NotImplementedYet()


@router.delete(
    "/resource-unavailabilities/{unavailability_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[allow(D, A)],
    responses=NOT_FOUND,
)
def delete_unavailability(unavailability_id: PathId) -> None:
    """Cancel an unavailability window. (RT-008, RT-009)"""
    raise NotImplementedYet()


@router.get("/reassignment-proposals", dependencies=[allow(A)])
def list_reassignment_proposals(filters: Annotated[ReassignmentProposalFilter, Query()]) -> list[ReassignmentProposal]:
    """Visits to move to another car (car unavailable, or delay over the threshold), with ranked candidates. (RT-010, RT-007)

    Candidates cover the same area (SD-002, GFR-008); ranked by added distance. Visits that
    cannot be reassigned are flagged.
    """
    raise NotImplementedYet()


@router.post("/reassignments", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def reassign_visit(body: ReassignmentCreate) -> ReassignmentRead:
    """Move a visit to the car the administrator selected; new route versions, crew notified. (RT-010, SY-001)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- notifications
@router.get("/notifications", dependencies=[allow()])
def list_notifications(filters: Annotated[NotificationFilter, Query()]) -> Page[NotificationRead]:
    """The current user's notifications (ETA changes, doctor unavailable, dispatch, reassignment). (RT-011, RT-012)"""
    raise NotImplementedYet()


@router.patch("/notifications/{notification_id}", dependencies=[allow()], responses=NOT_FOUND_OR_CONFLICT)
def respond_to_notification(notification_id: PathId, body: NotificationUpdate) -> NotificationRead:
    """Mark read, or answer a proposed change: accept, choose another option, or cancel. (RT-011, RT-012)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- fleet positions
@router.get("/patrol-car-positions", dependencies=[allow(A)])
def get_patrol_car_positions() -> PatrolCarPositionCollection:
    """Live map layer: each car's last position and status. (RT-013, SD-004)"""
    raise NotImplementedYet()


@router.put(
    "/patrol-cars/{patrol_car_id}/position",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[allow(C, A)],
    responses=NOT_FOUND,
)
def update_patrol_car_position(patrol_car_id: PathId, body: PatrolCarPositionUpdate) -> None:
    """Report a car's GPS position (real or simulated) and optionally its status. (RT-013)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- plan change log
@router.get("/plan-changes", dependencies=[allow(A)])
def list_plan_changes(filters: Annotated[PlanChangeFilter, Query()]) -> Page[PlanChangeRead]:
    """History of real-time plan changes: trigger, old/new plan, approver, time. (SY-001)"""
    raise NotImplementedYet()


@router.get("/plan-changes/{change_id}", dependencies=[allow(A)], responses=problem_responses(404))
def get_plan_change(change_id: PathId) -> PlanChangeRead:
    """One plan change with its old and new plan snapshots. (SY-001)"""
    raise NotImplementedYet()
