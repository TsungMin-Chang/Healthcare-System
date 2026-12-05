"""Spatial module (SD-001 ... SD-006): locations, areas, patrol schedules, coverage, routes."""

import datetime as dt
from datetime import date, time
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.briefs import AppointmentBrief, AreaBrief, PatrolCarBrief
from app.schemas.common import (
    ApiModel,
    ApiRequest,
    AreaGeometry,
    DayOfWeek,
    Id,
    LineString,
    MultiPolygon,
    PageQuery,
    Point,
    QueryModel,
    TimePeriod,
)
from app.schemas.enums import AreaType, CoverageType, LocationType, PatrolCarStatus, RouteReason


# ---------------------------------------------------------------- locations
class LocationCreate(ApiRequest):
    """Give `geometry`, `address`, or both. An address without geometry is geocoded (PAT-001)."""

    address: str | None = Field(default=None, max_length=500)
    location_type: LocationType
    geometry: Point | None = Field(default=None, description="GeoJSON Point [lon, lat], SRID 4326.")

    @model_validator(mode="after")
    def _need_address_or_point(self):
        if self.geometry is None and not self.address:
            raise ValueError("give an address, a geometry, or both")
        return self


class LocationRead(ApiModel):
    location_id: int
    address: str | None = None
    location_type: LocationType
    geometry: Point
    updated_at: AwareDatetime


# ---------------------------------------------------------------- areas
class AreaCreate(ApiRequest):
    area_name: str = Field(min_length=1, max_length=200)
    area_type: AreaType
    required_from: time | None = Field(default=None, description="Daily required coverage start (SD-006).")
    required_to: time | None = Field(default=None, description="Daily required coverage end (SD-006).")
    geometry: AreaGeometry


class AreaUpdate(ApiRequest):
    area_name: str | None = Field(default=None, min_length=1, max_length=200)
    required_from: time | None = None
    required_to: time | None = None
    geometry: AreaGeometry | None = None


class AreaRead(ApiModel):
    area_id: int
    area_name: str
    area_type: AreaType
    required_from: time | None = None
    required_to: time | None = None
    geometry: MultiPolygon
    updated_at: AwareDatetime


class AreaFilter(PageQuery):
    area_type: AreaType | None = None


# ---------------------------------------------------------------- patrol schedules (car -> area assignments)
class PatrolScheduleCreate(ApiRequest):
    patrol_car_id: Id
    area_id: Id
    day_of_week: DayOfWeek
    start_time: time
    end_time: time
    coverage_type: CoverageType = CoverageType.routine

    @model_validator(mode="after")
    def _check_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class PatrolScheduleUpdate(ApiRequest):
    area_id: Id | None = None
    day_of_week: DayOfWeek | None = None
    start_time: time | None = None
    end_time: time | None = None
    coverage_type: CoverageType | None = None


class PatrolScheduleRead(ApiModel):
    patrol_schedule_id: int
    patrol_car_id: int
    area_id: int
    day_of_week: int
    start_time: time
    end_time: time
    coverage_type: CoverageType
    updated_at: AwareDatetime


class PatrolScheduleFilter(PageQuery):
    patrol_car_id: Id | None = None
    area_id: Id | None = None
    day_of_week: DayOfWeek | None = None


# ---------------------------------------------------------------- SD-002 coverage
class CoverageQuery(QueryModel):
    """Exactly one of `patient_id`, `location_id`, or `lon`+`lat`."""

    patient_id: Id | None = Field(default=None, description="Uses the patient's current primary location.")
    location_id: Id | None = None
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)
    at: AwareDatetime = Field(description="Date and time to check, e.g. 2026-12-01T10:00:00+08:00.")

    @model_validator(mode="after")
    def _exactly_one_target(self):
        given = [self.patient_id is not None, self.location_id is not None, self.lon is not None or self.lat is not None]
        if sum(given) != 1:
            raise ValueError("give exactly one of patient_id, location_id, or lon+lat")
        if (self.lon is None) != (self.lat is None):
            raise ValueError("lon and lat must be given together")
        return self


class CoveringPatrolCar(ApiModel):
    patrol_car: PatrolCarBrief
    area_id: int
    patrol_schedule_id: int
    coverage_type: CoverageType
    start_time: time
    end_time: time


class CoverageAreaRead(AreaBrief):
    geometry: MultiPolygon


class CoverageResult(ApiModel):
    at: AwareDatetime
    point: Point = Field(description="The location that was checked.")
    location_id: int | None = None
    covered: bool = Field(description="True when at least one assigned, available car covers the point at `at`.")
    message: str | None = Field(default=None, description="Explains why nothing covers the location, if so.")
    areas: list[CoverageAreaRead] = Field(description="Service areas whose polygon covers the point.")
    patrol_cars: list[CoveringPatrolCar]


# ---------------------------------------------------------------- SD-003 route planning / SD-004 display
class RoutePlanCreate(ApiRequest):
    route_date: date = Field(description="Calendar day in the application time zone.")
    area_id: Id
    patrol_car_id: Id
    departure: Point | None = Field(default=None, description="Defaults to the car's depot location.")
    appointment_ids: list[Id] | None = Field(
        default=None, description="Stops to visit. Default: the car's offline appointments in the area that day."
    )
    optimize_for: Literal["distance"] = Field(default="distance", description="SD-003 optimizes total road distance.")


class RouteStopRead(ApiModel):
    route_stop_id: int
    stop_seq: int
    location_id: int
    point: Point
    stop_type: str | None = Field(default=None, description="v3: depot, home_visit, pickup or dropoff.")
    appointment_id: int | None = None
    alert_id: int | None = None
    trip_id: int | None = Field(default=None, description="v3: the pickup or emergency trip of this stop.")
    eta: AwareDatetime | None = None
    delay_minutes: float | None = None
    arrived_at: AwareDatetime | None = None
    reachable: bool


class UnreachableStop(ApiModel):
    appointment_id: int | None = None
    alert_id: int | None = None
    location_id: int
    reason: str


class RouteSummary(ApiModel):
    route_id: int
    patrol_car_id: int
    route_date: date
    version: int
    is_active: bool
    reason: RouteReason
    supersedes_route_id: int | None = None
    distance_km: float | None = None
    est_minutes: float | None = None
    computed_at: AwareDatetime


class RouteRead(RouteSummary):
    geometry: LineString | None = Field(default=None, description="Driving path through all reachable stops.")
    stops: list[RouteStopRead] = Field(description="Ordered by stop_seq.")
    unreachable: list[UnreachableStop] = Field(default_factory=list)


class RouteFilter(PageQuery):
    patrol_car_id: Id | None = None
    route_date: date | None = None
    active_only: bool = True


# ---------------------------------------------------------------- SD-005 fastest route for one car
class TravelEstimateQuery(QueryModel):
    patrol_car_id: Id = Field(description="Origin: the car's current position (or depot if unknown).")
    patient_id: Id | None = Field(default=None, description="Destination: the patient's primary location.")
    location_id: Id | None = None

    @model_validator(mode="after")
    def _exactly_one_destination(self):
        if (self.patient_id is None) == (self.location_id is None):
            raise ValueError("give exactly one of patient_id or location_id")
        return self


class TravelEstimate(ApiModel):
    patrol_car: PatrolCarBrief
    origin: Point
    destination: Point
    destination_location_id: int | None = None
    travel_minutes: float
    distance_km: float
    uses_live_traffic: bool = Field(description="False when no live speeds were available (static costs, RT-001).")
    computed_at: AwareDatetime
    geometry: LineString


# ---------------------------------------------------------------- SD-006 coverage gaps
class CoverageGapQuery(QueryModel):
    date: dt.date
    area_ids: list[Id] | None = Field(default=None, description="Default: every patrol area with required hours.")


class CoverageGap(ApiModel):
    area: CoverageAreaRead
    required_from: time | None = None
    required_to: time | None = None
    uncovered_periods: list[TimePeriod]
    affected_appointments: list[AppointmentBrief]


class CoverageGapReport(ApiModel):
    date: dt.date
    computed_at: AwareDatetime
    gaps: list[CoverageGap]
    fully_covered_area_ids: list[int]


class PatrolCarPositionProps(ApiModel):
    """Feature properties for the live fleet map (RT-013)."""

    patrol_car_id: int
    plate_number: str
    status: PatrolCarStatus
    last_seen_at: AwareDatetime | None = None
    active_route_id: int | None = None
