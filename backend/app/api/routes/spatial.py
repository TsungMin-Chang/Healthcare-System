"""Spatial controller (SD-001 ... SD-006): areas, locations, patrol schedules, coverage, routing."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, D, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.schemas.common import Page, PathId
from app.schemas.spatial import (
    AreaCreate,
    AreaFilter,
    AreaRead,
    AreaUpdate,
    CoverageGapQuery,
    CoverageGapReport,
    CoverageQuery,
    CoverageResult,
    LocationCreate,
    LocationRead,
    PatrolScheduleCreate,
    PatrolScheduleFilter,
    PatrolScheduleRead,
    PatrolScheduleUpdate,
    RouteFilter,
    RoutePlanCreate,
    RouteRead,
    RouteSummary,
    TravelEstimate,
    TravelEstimateQuery,
)
from app.services.spatial_service import SpatialService
from app.workers.jobs import tdx_fetch

router = APIRouter(tags=["Spatial"], responses=PROTECTED_RESPONSES)


# ---------------------------------------------------------------- areas
@router.get("/areas", dependencies=[allow()])
def list_areas(filters: Annotated[AreaFilter, Query()], db: DbSession, settings: AppSettings) -> Page[AreaRead]:
    """List patrol and practice areas with their boundaries. (SD-001, SD-004)"""
    return SpatialService(db, settings).list_areas(filters)


@router.post("/areas", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)])
def create_area(body: AreaCreate, db: DbSession, settings: AppSettings) -> AreaRead:
    """Create a service area polygon. (SD-001)

    Rejects invalid geometries (`ST_IsValid`) and anything outside SRID 4326; a Polygon
    is stored as a one-part MultiPolygon.
    """
    return SpatialService(db, settings).create_area(body)


@router.get("/areas/{area_id}", dependencies=[allow()], responses=NOT_FOUND)
def get_area(area_id: PathId, db: DbSession, settings: AppSettings) -> AreaRead:
    """Get one area with its boundary. (SD-001, SD-004)"""
    return SpatialService(db, settings).get_area(area_id)


@router.patch("/areas/{area_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_area(area_id: PathId, body: AreaUpdate, db: DbSession, settings: AppSettings) -> AreaRead:
    """Rename an area, change its required hours, or redraw its boundary. (SD-001, SD-006)"""
    return SpatialService(db, settings).update_area(area_id, body)


# ---------------------------------------------------------------- locations
@router.post("/locations", status_code=status.HTTP_201_CREATED, dependencies=[allow(A, D, C, P)])
def create_location(body: LocationCreate, db: DbSession, settings: AppSettings) -> LocationRead:
    """Create a location from a point and/or an address (geocoded when no point is given). (SD-001, PAT-001)"""
    return SpatialService(db, settings).create_location(body)


@router.get("/locations/{location_id}", dependencies=[allow(A, D, C, P)], responses=NOT_FOUND)
def get_location(location_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings) -> LocationRead:
    """Get one location. (SD-001)"""
    return SpatialService(db, settings).get_location(location_id, user)


# ---------------------------------------------------------------- patrol schedules (assignments of cars to areas)
@router.get("/patrol-schedules", dependencies=[allow(A, C)])
def list_patrol_schedules(
    filters: Annotated[PatrolScheduleFilter, Query()], db: DbSession, settings: AppSettings
) -> Page[PatrolScheduleRead]:
    """List weekly patrol car -> area assignments. (SD-001)"""
    return SpatialService(db, settings).list_patrol_schedules(filters)


@router.post("/patrol-schedules", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)], responses=NOT_FOUND)
def create_patrol_schedule(body: PatrolScheduleCreate, db: DbSession, settings: AppSettings) -> PatrolScheduleRead:
    """Assign a patrol car to an area for a weekday and time window. (SD-001)

    The administrator assigns; the system only validates (car and area exist, area is a
    patrol area, start < end).
    """
    return SpatialService(db, settings).create_patrol_schedule(body)


@router.get("/patrol-schedules/{patrol_schedule_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def get_patrol_schedule(patrol_schedule_id: PathId, db: DbSession, settings: AppSettings) -> PatrolScheduleRead:
    """Get one patrol schedule entry. (SD-001)"""
    return SpatialService(db, settings).get_patrol_schedule(patrol_schedule_id)


@router.patch("/patrol-schedules/{patrol_schedule_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_patrol_schedule(
    patrol_schedule_id: PathId, body: PatrolScheduleUpdate, db: DbSession, settings: AppSettings
) -> PatrolScheduleRead:
    """Change a patrol schedule entry. (SD-001)"""
    return SpatialService(db, settings).update_patrol_schedule(patrol_schedule_id, body)


@router.delete(
    "/patrol-schedules/{patrol_schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[allow(A)],
    responses=NOT_FOUND,
)
def delete_patrol_schedule(patrol_schedule_id: PathId, db: DbSession, settings: AppSettings) -> None:
    """Remove a patrol schedule entry. (SD-001)"""
    SpatialService(db, settings).delete_patrol_schedule(patrol_schedule_id)


# ---------------------------------------------------------------- queries
@router.get("/coverages", dependencies=[allow(A, D, P)], responses=NOT_FOUND)
def find_coverage(
    query: Annotated[CoverageQuery, Query()], user: CurrentUser, db: DbSession, settings: AppSettings
) -> CoverageResult:
    """Find the service areas covering a location and the patrol cars assigned there at a time. (SD-002, SD-004)

    `ST_Covers(area.geom, location.geom)` joined with `patrol_schedule` on weekday and
    time, excluding cars with a `resource_unavailability` window at that time (RT-009).
    Returns `covered=false` and a message when no assigned car covers the location.
    """
    return SpatialService(db, settings).find_coverage(query, user)


@router.get("/coverage-gaps", dependencies=[allow(A)])
def find_coverage_gaps(
    query: Annotated[CoverageGapQuery, Query()], db: DbSession, settings: AppSettings
) -> CoverageGapReport:
    """Compare required coverage with assignments for a day; list uncovered periods and affected visits. (SD-006, SD-004)"""
    return SpatialService(db, settings).find_coverage_gaps(query)


@router.post("/routes", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def plan_route(body: RoutePlanCreate, db: DbSession, settings: AppSettings) -> RouteRead:
    """Plan the visit order and driving route for a car's appointments in an area on a day. (SD-003)

    pgRouting: snap stops to the network, `pgr_dijkstraCostMatrix` (cost = length),
    `pgr_TSP` for the order, `pgr_dijkstra` between consecutive stops. Saves a `route`
    (reason `planned`) with ordered `route_stop` rows; a replanned day becomes a new
    version. Stops missing from the cost matrix are returned in `unreachable`.
    Also starts a TDX refresh if one is due (RT-001, on demand); if the new speeds make today's route
    5+ minutes slower, it is re-planned automatically (RT-003).
    """
    tdx_fetch.request_refresh(settings, "route planning")
    return SpatialService(db, settings).plan_route(body)


@router.get("/routes", dependencies=[allow(A, C)])
def list_routes(
    filters: Annotated[RouteFilter, Query()], user: CurrentUser, db: DbSession, settings: AppSettings
) -> Page[RouteSummary]:
    """List routes by car and date (crew see only their car's routes). (SD-004, SD-003)"""
    return SpatialService(db, settings).list_routes(filters, user)


@router.get("/routes/{route_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def get_route(route_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings) -> RouteRead:
    """Get a route with its geometry, ordered stops, ETAs, delays and unreachable stops. (SD-004, SD-003, RT-007)"""
    return SpatialService(db, settings).get_route(route_id, user)


@router.get("/travel-estimates", dependencies=[allow(A, C)], responses=NOT_FOUND)
def estimate_travel(
    query: Annotated[TravelEstimateQuery, Query()], user: CurrentUser, db: DbSession, settings: AppSettings
) -> TravelEstimate:
    """Fastest road route and travel time from a patrol car to a patient or location. (SD-005, RT-001)

    `pgr_dijkstra` with cost = travel time; uses live speeds and active traffic events
    when available (RT-001, RT-002), otherwise static costs.
    """
    return SpatialService(db, settings).estimate_travel(query, user)
