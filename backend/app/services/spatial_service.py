"""Spatial use cases (SD-001 ... SD-006).

SD-001 (done): areas, locations and patrol schedules (car -> area assignments), with validation.
SD-002 ... SD-006: coverage, route planning, travel time, coverage gaps (next steps).
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, NotFound
from app.core.region import check_in_region, geocode
from app.core.security import Principal
from app.repositories.postgres.area_repository import AreaRepository
from app.repositories.postgres.location_repository import LocationRepository
from app.repositories.postgres.patrol_car_repository import PatrolCarRepository
from app.repositories.postgres.patrol_schedule_repository import PatrolScheduleRepository
from app.schemas.common import Page
from app.schemas.enums import AreaType, Role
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
    RoutePlanCreate,
    RouteRead,
    TravelEstimate,
    TravelEstimateQuery,
)
from app.services.paging import to_page


def save_location(repo: LocationRepository, body: LocationCreate):
    """Insert a location from a point, or geocode the address when no point is given (SD-001, PAT-001).

    Returns the new `location` row. Does not commit. Shared with the patient service.
    """
    if body.geometry is not None:
        lon, lat = body.geometry.coordinates[0], body.geometry.coordinates[1]
    else:
        lon, lat = geocode(body.address or "")
    check_in_region(lon, lat)
    return repo.create(body.address, body.location_type.value, lon, lat)


def _check_required_hours(required_from, required_to) -> None:
    if (required_from is None) != (required_to is None):
        raise ApiError(422, "invalid_value", "Give both required_from and required_to, or neither.")
    if required_from is not None and required_to <= required_from:
        raise ApiError(422, "invalid_value", "required_to must be after required_from.")


class SpatialService:
    """Uses area, location, patrol_schedule, unavailability, routing and route repositories."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._areas = AreaRepository(session)
        self._locations = LocationRepository(session)
        self._schedules = PatrolScheduleRepository(session)
        self._cars = PatrolCarRepository(session)

    # ------------------------------------------------------------ SD-001 areas
    def list_areas(self, filters: AreaFilter) -> Page[AreaRead]:
        area_type = filters.area_type.value if filters.area_type else None
        rows, total = self._areas.search(area_type, filters.limit, filters.offset)
        return to_page(rows, total, filters, AreaRead)

    def get_area(self, area_id: int) -> AreaRead:
        row = self._areas.get(area_id)
        if row is None:
            raise NotFound("Area", area_id)
        return AreaRead.model_validate(row)

    def _check_polygon(self, geojson: str) -> None:
        problem = self._areas.geometry_problem(geojson)
        if problem:
            raise ApiError(422, "invalid_geometry", f"The area boundary is not a valid polygon: {problem}.")

    def create_area(self, body: AreaCreate) -> AreaRead:
        _check_required_hours(body.required_from, body.required_to)
        geojson = body.geometry.model_dump_json(exclude_none=True)
        self._check_polygon(geojson)
        values = body.model_dump(exclude={"geometry"}, mode="json")
        with database_errors(self._session):
            row = self._areas.create(values, geojson)
            self._session.commit()
        return AreaRead.model_validate(row)

    def update_area(self, area_id: int, body: AreaUpdate) -> AreaRead:
        current = self._areas.get(area_id)
        if current is None:
            raise NotFound("Area", area_id)
        changes = body.model_dump(exclude_unset=True, exclude={"geometry"})
        _check_required_hours(
            changes.get("required_from", current.required_from), changes.get("required_to", current.required_to)
        )
        geojson = body.geometry.model_dump_json(exclude_none=True) if body.geometry is not None else None
        if geojson:
            self._check_polygon(geojson)
        with database_errors(self._session):
            row = self._areas.update(area_id, changes, geojson)
            self._session.commit()
        return AreaRead.model_validate(row)

    # ------------------------------------------------------------ SD-001 locations
    def create_location(self, body: LocationCreate) -> LocationRead:
        with database_errors(self._session):
            row = save_location(self._locations, body)
            self._session.commit()
        return LocationRead.model_validate(row)

    def get_location(self, location_id: int, principal: Principal) -> LocationRead:
        row = self._locations.get(location_id)
        if row is None:
            raise NotFound("Location", location_id)
        # Patients may read clinics, depots and their own addresses, not other patients' homes.
        if principal.role == Role.patient and row.location_type not in ("clinic", "depot"):
            if not self._is_patients_location(principal.patient_id, location_id):
                raise NotFound("Location", location_id)
        return LocationRead.model_validate(row)

    def _is_patients_location(self, patient_id: int | None, location_id: int) -> bool:
        return bool(
            patient_id
            and self._session.execute(
                text("SELECT EXISTS (SELECT 1 FROM patient_location WHERE patient_id = :p AND location_id = :l)"),
                {"p": patient_id, "l": location_id},
            ).scalar_one()
        )

    # ------------------------------------------------------------ SD-001 patrol schedules
    def list_patrol_schedules(self, filters: PatrolScheduleFilter) -> Page[PatrolScheduleRead]:
        rows, total = self._schedules.search(
            filters.patrol_car_id, filters.area_id, filters.day_of_week, filters.limit, filters.offset
        )
        return to_page(rows, total, filters, PatrolScheduleRead)

    def get_patrol_schedule(self, patrol_schedule_id: int) -> PatrolScheduleRead:
        row = self._schedules.get(patrol_schedule_id)
        if row is None:
            raise NotFound("Patrol schedule", patrol_schedule_id)
        return PatrolScheduleRead.model_validate(row)

    def _check_patrol_area(self, area_id: int) -> None:
        area = self._areas.get(area_id)
        if area is None:
            raise NotFound("Area", area_id)
        if area.area_type != AreaType.patrol.value:
            raise ApiError(422, "not_a_patrol_area", f"Area {area_id} is a {area.area_type} area, not a patrol area.")

    def create_patrol_schedule(self, body: PatrolScheduleCreate) -> PatrolScheduleRead:
        if self._cars.get(body.patrol_car_id) is None:
            raise NotFound("Patrol car", body.patrol_car_id)
        self._check_patrol_area(body.area_id)
        with database_errors(self._session):
            row = self._schedules.create(body.model_dump(mode="json"))
            self._session.commit()
        return PatrolScheduleRead.model_validate(row)

    def update_patrol_schedule(self, patrol_schedule_id: int, body: PatrolScheduleUpdate) -> PatrolScheduleRead:
        current = self._schedules.get(patrol_schedule_id)
        if current is None:
            raise NotFound("Patrol schedule", patrol_schedule_id)
        changes = body.model_dump(exclude_unset=True, mode="json")
        if "area_id" in changes:
            self._check_patrol_area(changes["area_id"])
        start = body.start_time if body.start_time is not None else current.start_time
        end = body.end_time if body.end_time is not None else current.end_time
        if end <= start:
            raise ApiError(422, "invalid_value", "end_time must be after start_time.")
        with database_errors(self._session):
            row = self._schedules.update(patrol_schedule_id, changes)
            self._session.commit()
        return PatrolScheduleRead.model_validate(row)

    def delete_patrol_schedule(self, patrol_schedule_id: int) -> None:
        with database_errors(self._session):
            deleted = self._schedules.delete(patrol_schedule_id)
            self._session.commit()
        if not deleted:
            raise NotFound("Patrol schedule", patrol_schedule_id)

    # ------------------------------------------------------------ SD-002 ... SD-006 (next steps)
    def find_coverage(self, query: CoverageQuery) -> CoverageResult:
        """SD-002: ST_Covers + patrol_schedule at the weekday/time, minus unavailable cars (RT-009)."""
        raise NotImplementedError

    def plan_route(self, body: RoutePlanCreate) -> RouteRead:
        """SD-003: snap stops, cost matrix (length), pgr_TSP order, pgr_dijkstra legs; save a new route version."""
        raise NotImplementedError

    def estimate_travel(self, query: TravelEstimateQuery) -> TravelEstimate:
        """SD-005: pgr_dijkstra with travel-time cost; live speeds when fresh, static otherwise (RT-001)."""
        raise NotImplementedError

    def find_coverage_gaps(self, query: CoverageGapQuery) -> CoverageGapReport:
        """SD-006: required hours minus the union of schedules (minus unavailability) per area."""
        raise NotImplementedError
