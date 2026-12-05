"""Assembles the routers: /health plus one /api router per module."""

from fastapi import APIRouter

from app.api.annotations import annotate_routes
from app.api.health import router as health_router
from app.api.routes import admin, auth, diagnosis, graph, patients, realtime, records, scheduling, spatial, trips

MODULE_ROUTERS: tuple[APIRouter, ...] = (
    auth.router,
    patients.router,
    spatial.router,
    scheduling.router,
    graph.router,
    diagnosis.router,
    records.router,
    records.public,
    realtime.router,
    admin.router,
    trips.router,  # v3 only: pickups and urgent doctor
)

# Must run before the routers are included (see app.api.annotations).
annotate_routes(route for router in (health_router, *MODULE_ROUTERS) for route in router.routes)

api_router = APIRouter()
for _router in MODULE_ROUTERS:
    api_router.include_router(_router)

__all__ = ["api_router", "health_router"]
