"""Traffic (RT-001 ... RT-004).

* RT-002: the crew or the administrator marks a road blocked or slow (`traffic_event`, source
  `manual`). A point is saved as its nearest road segment, so the block hits that road only.
* RT-001: live speeds from TDX (`app/workers/jobs/tdx_fetch.py`) go to `live_edge_speed`. Routing
  (SD-003, SD-005) reads every edge through the live costs: recent speeds, blocked roads removed,
  slow roads multiplied by `cost_factor` (see RoutingRepository). No live data: static costs.
* RT-003: an active route of today gets a new version (reason `traffic`) when a blocked road is on
  it, or when its remaining arrival times grow by at least RECALC_MINUTES or 20 %. After a
  reported event (RT-002) only the routes on that event's roads are checked, after the API has
  answered (`reroute_after_event`, run as a background task); after a TDX refresh (RT-001) every
  active route is, since speeds can change anywhere. Patients whose arrival moved by
  >= ETA_CHANGE_NOTIFY_MINUTES are notified (RT-011). Each new version is logged (SY-001).
  The crew or the administrator can also recalculate a route by hand.
* RT-004: active events with the routes, cars and visits they affect, as GeoJSON for the map.
"""

import json
import logging

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import now_in
from app.repositories.postgres.plan_change_repository import PlanChangeRepository
from app.repositories.postgres.route_repository import RouteRepository
from app.repositories.postgres.routing_repository import RoutingRepository
from app.repositories.postgres.traffic_repository import TrafficRepository
from app.schemas.common import Page
from app.schemas.enums import Role
from app.schemas.realtime import (
    RouteRecalculationCreate,
    RouteRecalculationRead,
    TrafficEventCreate,
    TrafficEventFilter,
    TrafficEventRead,
    TrafficEventUpdate,
    TrafficFeedStatus,
    TrafficImpactCollection,
)
from app.services.paging import to_page
from app.services.spatial_service import SpatialService
from app.workers.jobs.tdx_fetch import has_tdx_key

log = logging.getLogger(__name__)
RECALC_MINUTES = 5   # RT-003 "slower": the remaining route takes >= 5 minutes (or 20 %) longer


class TrafficService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._traffic = TrafficRepository(session)
        self._routing = RoutingRepository(session)
        self._routes = RouteRepository(session)

    def _today(self):
        return now_in(self._settings.tz).date()

    # ------------------------------------------------------------ RT-002 events
    def list_events(self, filters: TrafficEventFilter) -> Page[TrafficEventRead]:
        bbox = [float(x) for x in filters.bbox.split(",")] if filters.bbox else None
        rows, total = self._traffic.search(filters.active_only, filters.source.value if filters.source else None,
                                           bbox, filters.limit, filters.offset)
        return to_page(rows, total, filters, TrafficEventRead)

    def get_event(self, traffic_event_id: int) -> TrafficEventRead:
        row = self._traffic.get(traffic_event_id)
        if row is None:
            raise NotFound("Traffic event", traffic_event_id)
        return TrafficEventRead.model_validate(row)

    def _geojson(self, geometry) -> str:
        shape = geometry.model_dump(exclude_none=True)
        if shape["type"] == "Point" and self._routing.has_road_network():
            segment = self._routing.nearest_segment(*shape["coordinates"][:2])
            if segment is not None and segment.near:   # within ~100 m of a road: block that road
                return segment.geojson
        return json.dumps(shape)

    def report_event(self, body: TrafficEventCreate, principal: Principal) -> TrafficEventRead:
        now = self._session.execute(text("SELECT now()")).scalar_one()
        if body.ends_at is not None and body.ends_at <= now:
            raise ApiError(422, "invalid_value", "ends_at must be in the future.")
        with database_errors(self._session):
            event_id = self._traffic.create(
                {"event_type": body.event_type.value, "severity": body.severity, "is_blocked": body.is_blocked,
                 "cost_factor": body.cost_factor, "ends_at": body.ends_at, "source": "manual",
                 "reported_by": principal.user_id},
                self._geojson(body.geometry),
            )
            self._session.commit()
        return self.get_event(event_id)

    def update_event(self, traffic_event_id: int, body: TrafficEventUpdate) -> TrafficEventRead:
        if self._traffic.get(traffic_event_id) is None:
            raise NotFound("Traffic event", traffic_event_id)
        changes = body.model_dump(exclude_unset=True)
        if changes:
            with database_errors(self._session):
                self._traffic.update(traffic_event_id, changes)
                self._session.commit()
        return self.get_event(traffic_event_id)

    # ------------------------------------------------------------ RT-004 map layer
    def impacts(self) -> TrafficImpactCollection:
        rows = self._traffic.impacts(self._today(), self._routing.has_road_network())
        return TrafficImpactCollection(type="FeatureCollection", features=[
            {"type": "Feature", "geometry": r.geometry,
             "properties": {"traffic_event_id": r.traffic_event_id, "event_type": r.event_type,
                            "is_blocked": r.is_blocked, "ends_at": r.ends_at,
                            "affected_route_ids": list(r.route_ids), "affected_patrol_car_ids": list(r.car_ids),
                            "affected_appointment_ids": list(r.appointment_ids)}}
            for r in rows
        ])

    # ------------------------------------------------------------ RT-001 feed status
    def feed_status(self) -> TrafficFeedStatus:
        counts = self._traffic.feed_counts()
        has_key = has_tdx_key(self._settings)
        interval = self._settings.tdx_fetch_interval_minutes
        now = self._session.execute(text("SELECT now()")).scalar_one()
        last = counts.last_observed_at
        return TrafficFeedStatus(
            source="tdx" if has_key else "none", interval_minutes=interval, last_observed_at=last,
            edges_with_live_speed=counts.edges_with_live_speed, active_tdx_events=counts.active_tdx_events,
            is_stale=last is None or (now - last).total_seconds() > 2 * interval * 60,
        )

    # ------------------------------------------------------------ RT-003 re-routing
    def reroute_affected(self, trigger_ref: str, traffic_event_id: int | None = None) -> list[int]:
        """New versions for today's active routes the traffic slows down or blocks. Returns new route ids.

        With `traffic_event_id` (RT-002) only the routes on that event's roads are checked: a route
        whose path does not use them cannot be slower because of it. Without it (TDX refresh) every
        active route is checked. Each route is handled in its own transaction, so one failure does
        not undo the others."""
        if not self._routing.has_road_network():
            return []
        today = self._today()
        touched: set[int] = set()
        blocked: set[int] = set()
        for row in self._traffic.impacts(today, True, traffic_event_id):
            touched |= set(row.route_ids)
            if row.is_blocked:
                blocked |= set(row.route_ids)
        routes = self._routes.active_on(today)
        if traffic_event_id is not None:
            routes = [route for route in routes if route.route_id in touched]
        new_ids = []
        for route in routes:
            try:
                result = self._recalculate(route, trigger_ref, None, force=route.route_id in blocked,
                                           min_slower=RECALC_MINUTES)
            except ApiError as error:
                self._session.rollback()
                log.warning("RT-003: route %s not recalculated: %s", route.route_id, error.detail)
                continue
            if result is not None:
                new_ids.append(result[0])
        return new_ids

    def _recalculate(self, route, trigger_ref: str, approved_by: int | None, *, force: bool,
                     min_slower: float | None, trigger_type: str = "traffic"):
        """Re-plan one route and log it; returns (new route id, minutes later, change id) or None."""
        spatial = SpatialService(self._session, self._settings)
        before = spatial.get_route(route.route_id, None)
        with database_errors(self._session):
            result = spatial.replan_remaining(route.patrol_car_id, route.route_date, "traffic",
                                              min_slower_minutes=min_slower, force=force)
            if result is None:
                self._session.rollback()
                return None
            change_id = PlanChangeRepository(self._session).append(
                trigger_type, trigger_ref,
                {"route_id": route.route_id, "est_minutes": before.est_minutes,
                 "stops": [s.appointment_id or s.alert_id for s in before.stops if s.arrived_at is None]},
                {"route_id": result["route_id"], "slower_minutes": result["slower_minutes"],
                 "delays": [{"appointment_id": a, "minutes": m} for a, _, _, m in result["delays"]]},
                approved_by,
            )
            self._session.commit()
        return result["route_id"], result["slower_minutes"], change_id

    def recalculate(self, route_id: int, body: RouteRecalculationCreate, principal: Principal) -> RouteRecalculationRead:
        spatial = SpatialService(self._session, self._settings)
        route = self._routes.get(route_id)
        if route is None or not spatial._crew_may_see(principal, route.patrol_car_id, route.route_date):
            raise NotFound("Route", route_id)
        if not route.is_active:
            raise Conflict("route_not_active", f"Route {route_id} was replaced by a newer version.")
        if route.route_date < self._today():
            raise Conflict("route_in_past", f"Route {route_id} is for a past day.")
        if body.traffic_event_id is not None and self._traffic.get(body.traffic_event_id) is None:
            raise NotFound("Traffic event", body.traffic_event_id)
        ref = f"traffic_event:{body.traffic_event_id}" if body.traffic_event_id else f"route:{route_id}"
        approver = principal.user_id if principal.role in (Role.admin, Role.crew) else None
        result = self._recalculate(route, ref, approver, force=True, min_slower=None,
                                   trigger_type=body.trigger_type.value)
        if result is None:
            raise Conflict("nothing_to_plan", "The car has no visits left on this route.")
        new_id, slower, change_id = result
        return RouteRecalculationRead(previous_route_id=route_id, route=spatial.get_route(new_id, None),
                                      eta_change_minutes=slower, plan_change_id=change_id)


def reroute_after_event(session_factory: sessionmaker[Session], settings: Settings, traffic_event_id: int) -> None:
    """RT-003 after an RT-002 report or change. Runs after the API has answered (BackgroundTasks),
    in its own session; the new route versions show in `/routes`, `/plan-changes` and `/traffic-impacts`."""
    with session_factory() as session:
        try:
            new_ids = TrafficService(session, settings).reroute_affected(
                f"traffic_event:{traffic_event_id}", traffic_event_id=traffic_event_id)
            log.info("RT-003: traffic event %s re-planned routes %s", traffic_event_id, new_ids)
        except Exception:   # nobody waits for this answer: log it instead of losing it
            session.rollback()
            log.exception("RT-003: re-planning after traffic event %s failed", traffic_event_id)
