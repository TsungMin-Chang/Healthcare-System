"""System controller: GET /health (SY-004). Public, used by the container healthcheck."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.config import Settings, get_settings
from app.repositories.graph.health_repository import GraphHealthRepository
from app.repositories.postgres.health_repository import PostgresHealthRepository
from app.schemas.health import HealthReport
from app.services.health_service import HealthService

router = APIRouter(tags=["System"])


def get_health_service(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> HealthService:
    return HealthService(
        PostgresHealthRepository(request.app.state.db_engine),
        GraphHealthRepository(request.app.state.graph_driver, settings.neo4j_database),
        settings,
    )


@router.get(
    "/health",
    responses={503: {"model": HealthReport, "description": "At least one database is unreachable (`status: degraded`)."}},
)
def health(response: Response, service: Annotated[HealthService, Depends(get_health_service)]) -> HealthReport:
    """Report the server time, each database's time and clock skew, and database reachability. (SY-004)

    200 when PostgreSQL and Neo4j both answer, 503 otherwise. Times are ISO 8601 with offset.
    """
    report = service.check()
    if report.status != "ok":
        response.status_code = 503
    return report
