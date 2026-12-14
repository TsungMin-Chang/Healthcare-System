"""Emergency dispatch (RT-006) and the emergency stop in the car's route (RT-007).

RT-006 propose: cars that are not unavailable, have crew on shift now and are not on another
emergency, nearest first by straight line (a prefilter), then ranked by road travel time from
their GPS position (else depot) to the patient (SD-005, live traffic included). Cars that carry
a doctor now (out on home visits) come first, because that doctor attends (GFR-013). The top
`max_candidates` are saved as `dispatch` rows with status `proposed`.

The administrator confirms one: the others are rejected, the alert becomes `dispatched`, the car
`en_route`, and the crew gets a `dispatch` notification with only the place, urgency and a
contact phone (no clinical record). Then RT-007:

* the car's route gets a new version (reason `emergency`) with the alert's place first and the
  remaining visits re-ordered by triage level, then road distance (SpatialService.replan_remaining);
* visits that arrive later than before are listed with their delay; patients whose arrival moved
  by >= ETA_CHANGE_NOTIFY_MINUTES are notified (RT-011);
* a visit delayed beyond that threshold can move to another car that carries a doctor with the same
  specialty who is free then (`GET /reassignment-proposals?route_id=...`, `POST /reassignments`);
  if no car can take it, the patient gets alternatives right away (RT-012);
* everything is logged in `plan_change_log` (SY-001) in the same transaction.

The crew acknowledges and completes the dispatch. The doctor who attends is assigned next with
`POST /emergency-alerts/{id}/doctor-assignment` (GFR-013), which also refreshes the route.
Without the road map, travel times are estimated from straight-line distance and no route is saved.
"""

import logging
from datetime import datetime, timedelta

from neo4j import Driver
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import now_in
from app.repositories.postgres.alert_repository import AlertRepository
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.doctor_repository import DoctorRepository
from app.repositories.postgres.notification_repository import NotificationRepository
from app.repositories.postgres.patrol_car_repository import PatrolCarRepository
from app.repositories.postgres.plan_change_repository import PlanChangeRepository
from app.repositories.postgres.route_repository import RouteRepository
from app.repositories.postgres.routing_repository import RoutingRepository
from app.schemas.briefs import AppointmentBrief, PatrolCarBrief
from app.schemas.enums import DispatchStatus, Role
from app.schemas.realtime import (
    CrewDispatchRead,
    DelayedAppointment,
    DispatchProposalCreate,
    DispatchRead,
    DispatchUpdate,
    DispatchUpdateRead,
)
from app.schemas.spatial import LocationRead

log = logging.getLogger(__name__)
CITY_SPEED_KMH = 30.0     # fallback without the road map
URGENT_MINUTES = 40       # expected length of an emergency visit (GFR-013 default)
CROSS_CHECK = 10           # cars whose road time is computed (nearest by straight line)
ADMIN_STEPS = {DispatchStatus.confirmed, DispatchStatus.rejected}
CREW_STEPS = {DispatchStatus.acknowledged, DispatchStatus.completed}
NEXT = {   # allowed status changes
    DispatchStatus.proposed: {DispatchStatus.confirmed, DispatchStatus.rejected},
    DispatchStatus.confirmed: {DispatchStatus.acknowledged, DispatchStatus.completed},
    DispatchStatus.acknowledged: {DispatchStatus.completed},
}


class DispatchService:
    def __init__(self, session: Session, settings: Settings, graph: Driver | None = None) -> None:
        self._session = session
        self._settings = settings
        self._graph = graph
        self._alerts = AlertRepository(session)
        self._cars = PatrolCarRepository(session)
        self._doctors = DoctorRepository(session)
        self._notes = NotificationRepository(session)
        self._routing = RoutingRepository(session)

    def _now(self) -> datetime:
        return self._session.execute(text("SELECT now()")).scalar_one()

    def _alert(self, alert_id: int, *, for_update: bool = False):
        alert = self._alerts.get(alert_id, for_update=for_update)
        if alert is None:
            raise NotFound("Emergency alert", alert_id)
        return alert

    def _read(self, row) -> DispatchRead:
        now = self._now()
        return DispatchRead(
            dispatch_id=row.dispatch_id, alert_id=row.alert_id,
            patrol_car=PatrolCarBrief(patrol_car_id=row.patrol_car_id, plate_number=row.plate_number,
                                      status=row.car_status),
            proposal_rank=row.proposal_rank, est_minutes=row.est_minutes,
            doctor_id=self._doctors.doctor_in_car(row.patrol_car_id, now, now + timedelta(minutes=URGENT_MINUTES)),
            status=row.status, proposed_at=row.proposed_at, confirmed_by=row.confirmed_by,
            confirmed_at=row.confirmed_at, acknowledged_at=row.acknowledged_at,
        )

    # ------------------------------------------------------------ RT-006 proposals
    def _road_minutes(self, from_lon: float, from_lat: float, to_vid: int | None, meters: float) -> float | None:
        if to_vid is None:   # no road map: straight line at city speed
            return round(meters / 1000 / CITY_SPEED_KMH * 60, 1)
        source = self._routing.nearest_vertex(from_lon, from_lat)
        path = self._routing.shortest_path(source, to_vid, "time")
        return None if path is None else round(float(path.seconds) / 60, 1)

    def propose(self, alert_id: int, body: DispatchProposalCreate) -> list[DispatchRead]:
        with database_errors(self._session):
            alert = self._alert(alert_id, for_update=True)
            if alert.status != "open":
                raise Conflict("alert_not_open", f"Alert {alert_id} is {alert.status}.")
            if alert.urgency_level == 3:
                raise Conflict("not_urgent", "Dispatch is for critical (1) and urgent (2) alerts; "
                                             "book a regular home visit for urgency 3.")
            if self._alerts.confirmed_dispatch(alert_id) is not None:
                raise Conflict("already_dispatched", f"A car is already on its way to alert {alert_id}.")
            lon, lat = alert.geometry["coordinates"][0], alert.geometry["coordinates"][1]
            target = self._routing.nearest_vertex(lon, lat) if self._routing.has_road_network() else None
            now = self._now()
            ranked = []
            for car in self._alerts.dispatch_candidates(alert_id, lon, lat, CROSS_CHECK):
                minutes = self._road_minutes(car.lon, car.lat, target, float(car.meters))
                if minutes is None:
                    continue   # no road connects the car to the patient (blocked roads)
                doctor = self._doctors.doctor_in_car(car.patrol_car_id, now, now + timedelta(minutes=URGENT_MINUTES))
                ranked.append((doctor is None, minutes, car.patrol_car_id))
            ranked.sort()
            if not ranked:
                raise Conflict("no_car_available", "No patrol car with crew on shift can reach the patient now.")
            self._alerts.drop_open_proposals(alert_id)
            for rank, (_, minutes, car_id) in enumerate(ranked[:body.max_candidates], 1):
                self._alerts.add_dispatch(alert_id, car_id, rank, minutes)
            self._session.commit()
        return [self._read(r) for r in self._alerts.dispatches(alert_id) if r.status == "proposed"]

    def list_for_alert(self, alert_id: int) -> list[DispatchRead]:
        self._alert(alert_id)
        return [self._read(r) for r in self._alerts.dispatches(alert_id)]

    # ------------------------------------------------------------ crew view
    def _crew_on_car(self, principal: Principal, patrol_car_id: int) -> bool:
        if principal.role != Role.crew:
            return True
        return bool(self._session.execute(text("""
            SELECT EXISTS (SELECT 1 FROM car_crew_assignment WHERE crew_member_id = :m AND patrol_car_id = :c
                              AND shift_start < now() + interval '1 day' AND shift_end > now() - interval '1 day')
        """), {"m": principal.crew_member_id, "c": patrol_car_id}).scalar_one())

    def _visible(self, dispatch_id: int, principal: Principal, *, for_update: bool = False):
        row = self._alerts.dispatch(dispatch_id, for_update=for_update)
        if row is None or not self._crew_on_car(principal, row.patrol_car_id):
            raise NotFound("Dispatch", dispatch_id)
        if principal.role == Role.crew and row.status in ("proposed", "rejected"):
            raise NotFound("Dispatch", dispatch_id)   # the crew sees a dispatch once it is confirmed
        return row

    def crew_view(self, dispatch_id: int, principal: Principal) -> CrewDispatchRead:
        from app.services.spatial_service import SpatialService

        row = self._visible(dispatch_id, principal)
        alert = self._alert(row.alert_id)
        route = None
        active = RouteRepository(self._session).active_for(row.patrol_car_id, now_in(self._settings.tz).date())
        if active is not None:
            route = SpatialService(self._session, self._settings).get_route(active.route_id, None)
        return CrewDispatchRead(
            dispatch_id=row.dispatch_id, alert_id=row.alert_id, status=row.status, urgency_level=alert.urgency_level,
            location=LocationRead(location_id=alert.location_id, address=alert.address,
                                  location_type=alert.location_type, geometry=alert.geometry,
                                  updated_at=alert.location_updated_at),
            contact_phone=self._alerts.contact_phone(alert.patient_id), route=route,
        )

    # ------------------------------------------------------------ status changes
    def update(self, dispatch_id: int, body: DispatchUpdate, principal: Principal) -> DispatchUpdateRead:
        wanted = DispatchStatus(body.status)
        if principal.role == Role.crew and wanted in ADMIN_STEPS:
            raise ApiError(403, "forbidden", "Only the administrator confirms or rejects a proposal.")
        route = None
        delayed: list[DelayedAppointment] = []
        change_id = None
        with database_errors(self._session):
            row = self._visible(dispatch_id, principal, for_update=True)
            if wanted not in NEXT.get(DispatchStatus(row.status), set()):
                raise Conflict("invalid_transition", f"Dispatch {dispatch_id} is {row.status}; it cannot become {wanted}.")
            now = self._now()
            if wanted == DispatchStatus.rejected:
                self._alerts.update_dispatch(dispatch_id, {"status": "rejected"})
            elif wanted == DispatchStatus.acknowledged:
                self._alerts.update_dispatch(dispatch_id, {"status": "acknowledged", "acknowledged_at": now})
            elif wanted == DispatchStatus.completed:
                self._alerts.update_dispatch(dispatch_id, {"status": "completed"})
                self._cars.update(row.patrol_car_id, {"status": "idle"})
            else:
                route, delayed, change_id = self._confirm(row, principal, now)
            self._session.commit()
        return DispatchUpdateRead(dispatch=self._read(self._alerts.dispatch(dispatch_id)), route=route,
                                  delayed_appointments=delayed, plan_change_id=change_id)

    def _confirm(self, row, principal: Principal, now: datetime):
        alert = self._alert(row.alert_id, for_update=True)
        if alert.status not in ("open", "dispatched"):
            raise Conflict("alert_not_open", f"Alert {row.alert_id} is {alert.status}.")
        if self._alerts.confirmed_dispatch(row.alert_id) is not None:
            raise Conflict("already_dispatched", f"A car is already on its way to alert {row.alert_id}.")
        if self._cars.get(row.patrol_car_id).status == "unavailable":
            raise Conflict("car_unavailable", f"Patrol car {row.patrol_car_id} became unavailable.")
        self._alerts.update_dispatch(row.dispatch_id, {"status": "confirmed", "confirmed_by": principal.user_id,
                                                       "confirmed_at": now})
        self._alerts.reject_other_proposals(row.alert_id, row.dispatch_id)
        if alert.status == "open":
            self._alerts.update(row.alert_id, {"status": "dispatched"})
        self._cars.update(row.patrol_car_id, {"status": "en_route"})
        message = {"dispatch_id": row.dispatch_id, "alert_id": row.alert_id, "patrol_car_id": row.patrol_car_id,
                   "address": alert.address, "urgency_level": alert.urgency_level,
                   "contact_phone": self._alerts.contact_phone(alert.patient_id), "est_minutes": row.est_minutes,
                   "message": "Emergency dispatch: drive to the patient now."}
        for user_id in self._notes.crew_users_of_car(row.patrol_car_id, now, now + timedelta(hours=1)):
            self._notes.notify(user_id, "dispatch", message)

        route_read, delayed, old_route_id = None, [], None
        if self._routing.has_road_network():
            route_read, delayed, old_route_id = self.insert_alert_stop(row.patrol_car_id, alert, principal)
        change_id = PlanChangeRepository(self._session).append(
            "alert", f"emergency_alert:{row.alert_id}",
            {"route_id": old_route_id, "proposals": [r.dispatch_id for r in self._alerts.dispatches(row.alert_id)]},
            {"dispatch_id": row.dispatch_id, "patrol_car_id": row.patrol_car_id,
             "route_id": route_read.route_id if route_read else None,
             "delayed": [{"appointment_id": d.appointment.appointment_id, "minutes": d.delay_minutes} for d in delayed]},
            principal.user_id,
        )
        return route_read, delayed, change_id

    def insert_alert_stop(self, patrol_car_id: int, alert, principal: Principal):
        """RT-007: new route version with the alert first; delayed visits, and alternatives for the
        patients of delayed visits no other car can take (once per visit). Does not commit."""
        from app.services.realtime_service import RealtimeService
        from app.services.spatial_service import SpatialService

        today = now_in(self._settings.tz).date()
        old = RouteRepository(self._session).active_for(patrol_car_id, today)
        spatial = SpatialService(self._session, self._settings)
        result = spatial.replan_remaining(patrol_car_id, today, "emergency", alert=alert)
        if result is None:
            return None, [], old.route_id if old else None
        threshold = self._settings.eta_change_notify_minutes
        appointments = AppointmentRepository(self._session)
        realtime = RealtimeService(self._session, self._settings, self._graph)
        delayed = []
        for appointment_id, before, after, minutes in result["delays"]:
            visit = appointments.get(appointment_id)
            over = minutes >= threshold
            if over and not realtime.delay_candidates(visit):
                realtime.offer_alternatives(visit, principal, "no_patrol_car",
                                            "Your visit is delayed by an emergency and no other patrol car can take it. "
                                            "Accept the proposed time, choose another option, or cancel.")
            delayed.append(DelayedAppointment(
                appointment=AppointmentBrief(
                    appointment_id=visit.appointment_id, patient_id=visit.patient_id, doctor_id=visit.doctor_id,
                    patrol_car_id=visit.patrol_car_id, location_id=visit.location_id, modality=visit.modality,
                    scheduled_start=visit.scheduled_start, scheduled_end=visit.scheduled_end, status=visit.status),
                previous_eta=before, new_eta=after, delay_minutes=minutes, exceeds_threshold=over,
            ))
        return spatial.get_route(result["route_id"], None), delayed, old.route_id if old else None
