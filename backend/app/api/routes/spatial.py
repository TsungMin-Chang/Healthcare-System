"""Spatial controller (SD-001 ... SD-006): areas, locations, patrol schedules, coverage, routing."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, D, P, allow
from app.core.errors import NotImplementedYet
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

router = APIRouter(tags=["Spatial"], responses=PROTECTED_RESPONSES)


# ---------------------------------------------------------------- areas
@router.get("/areas", dependencies=[allow()])
def list_areas(filters: Annotated[AreaFilter, Query()]) -> Page[AreaRead]:
    """List patrol and practice areas with their boundaries. (SD-001, SD-004)"""
    raise NotImplementedYet()


@router.post("/areas", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)])
def create_area(body: AreaCreate) -> AreaRead:
    """Create a service area polygon. (SD-001)

    Rejects invalid geometries (`ST_IsValid`) and anything outside SRID 4326; a Polygon
    is stored as a one-part MultiPolygon.
    """
    raise NotImplementedYet()


@router.get("/areas/{area_id}", dependencies=[allow()], responses=NOT_FOUND)
def get_area(area_id: PathId) -> AreaRead:
    """Get one area with its boundary. (SD-001, SD-004)"""
    raise NotImplementedYet()


@router.patch("/areas/{area_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_area(area_id: PathId, body: AreaUpdate) -> AreaRead:
    """Rename an area, change its required hours, or redraw its boundary. (SD-001, SD-006)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- locations
@router.post("/locations", status_code=status.HTTP_201_CREATED, dependencies=[allow(A, D, C, P)])
def create_location(body: LocationCreate) -> LocationRead:
    """Create a location from a point and/or an address (geocoded when no point is given). (SD-001, PAT-001)"""
    raise NotImplementedYet()


@router.get("/locations/{location_id}", dependencies=[allow(A, D, C, P)], responses=NOT_FOUND)
def get_location(location_id: PathId) -> LocationRead:
    """Get one location. (SD-001)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- patrol schedules (assignments of cars to areas)
@router.get("/patrol-schedules", dependencies=[allow(A, C)])
def list_patrol_schedules(filters: Annotated[PatrolScheduleFilter, Query()]) -> Page[PatrolScheduleRead]:
    """List weekly patrol car -> area assignments. (SD-001)"""
    raise NotImplementedYet()


@router.post("/patrol-schedules", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)], responses=NOT_FOUND)
def create_patrol_schedule(body: PatrolScheduleCreate) -> PatrolScheduleRead:
    """Assign a patrol car to an area for a weekday and time window. (SD-001)

    The administrator assigns; the system only validates (car and area exist, area is a
    patrol area, start < end).
    """
    raise NotImplementedYet()


@router.get("/patrol-schedules/{patrol_schedule_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def get_patrol_schedule(patrol_schedule_id: PathId) -> PatrolScheduleRead:
    """Get one patrol schedule entry. (SD-001)"""
    raise NotImplementedYet()


@router.patch("/patrol-schedules/{patrol_schedule_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_patrol_schedule(patrol_schedule_id: PathId, body: PatrolScheduleUpdate) -> PatrolScheduleRead:
    """Change a patrol schedule entry. (SD-001)"""
    raise NotImplementedYet()


@router.delete(
    "/patrol-schedules/{patrol_schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[allow(A)],
    responses=NOT_FOUND,
)
def delete_patrol_schedule(patrol_schedule_id: PathId) -> None:
    """Remove a patrol schedule entry. (SD-001)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- queries
@router.get("/coverages", dependencies=[allow(A, D, P)], responses=NOT_FOUND)
def find_coverage(query: Annotated[CoverageQuery, Query()]) -> CoverageResult:
    """Find the service areas covering a location and the patrol cars assigned there at a time. (SD-002, SD-004)

    `ST_Covers(area.geom, location.geom)` joined with `patrol_schedule` on weekday and
    time, excluding cars with a `resource_unavailability` window at that time (RT-009).
    Returns `covered=false` and a message when no assigned car covers the location.
    """
    raise NotImplementedYet()


@router.get("/coverage-gaps", dependencies=[allow(A)])
def find_coverage_gaps(query: Annotated[CoverageGapQuery, Query()]) -> CoverageGapReport:
    """Compare required coverage with assignments for a day; list uncovered periods and affected visits. (SD-006, SD-004)"""
    raise NotImplementedYet()


@router.post("/routes", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def plan_route(body: RoutePlanCreate) -> RouteRead:
    """Plan the visit order and driving route for a car's appointments in an area on a day. (SD-003)

    pgRouting: snap stops to the network, `pgr_dijkstraCostMatrix` (cost = length),
    `pgr_TSP` for the order, `pgr_dijkstra` between consecutive stops. Saves a `route`
    (reason `planned`) with ordered `route_stop` rows; a replanned day becomes a new
    version. Stops missing from the cost matrix are returned in `unreachable`.
    """
    raise NotImplementedYet()


@router.get("/routes", dependencies=[allow(A, C)])
def list_routes(filters: Annotated[RouteFilter, Query()]) -> Page[RouteSummary]:
    """List routes by car and date (crew see only their car's routes). (SD-004, SD-003)"""
    raise NotImplementedYet()


@router.get("/routes/{route_id}", dependencies=[allow(A, C)], responses=NOT_FOUND)
def get_route(route_id: PathId) -> RouteRead:
    """Get a route with its geometry, ordered stops, ETAs, delays and unreachable stops. (SD-004, SD-003, RT-007)"""
    raise NotImplementedYet()


@router.get("/travel-estimates", dependencies=[allow(A, C)], responses=NOT_FOUND)
def estimate_travel(query: Annotated[TravelEstimateQuery, Query()]) -> TravelEstimate:
    """Fastest road route and travel time from a patrol car to a patient or location. (SD-005, RT-001)

    `pgr_dijkstra` with cost = travel time; uses live speeds and active traffic events
    when available (RT-001, RT-002), otherwise static costs.
    """
    raise NotImplementedYet()
