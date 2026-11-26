"""Spatial use cases (SD-001 ... SD-006): coverage, route planning, travel time, coverage gaps."""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.schemas.spatial import (
    CoverageGapQuery,
    CoverageGapReport,
    CoverageQuery,
    CoverageResult,
    RoutePlanCreate,
    RouteRead,
    TravelEstimate,
    TravelEstimateQuery,
)


class SpatialService:
    """Uses area, location, patrol_schedule, unavailability, routing and route repositories."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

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
