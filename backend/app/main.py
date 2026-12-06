"""FastAPI application factory.

Run: `uvicorn app.main:app` (Docker Compose does this). API docs at /docs, spec at /openapi.json.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router, health_router
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, create_session_factory
from app.core.errors import PROBLEM_MEDIA_TYPE, install_error_handlers
from app.core.graph import create_graph_driver

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
API_TEST_PAGE = Path(__file__).with_name("api_test")

DESCRIPTION = """
Backend of the ADB final project: a mobile healthcare system with patrol cars, remote
diagnosis, spatial routing (PostgreSQL + PostGIS + pgRouting) and graph-based scheduling (Neo4j).

* **System of record:** PostgreSQL. Neo4j is a read-only projection kept in sync by an outbox worker.
* **Auth:** `Authorization: Bearer <JWT>` from `POST /api/auth/login`. Each operation lists
  its roles (`x-roles`) and the requirement IDs it serves (`x-requirements`).
* **Formats:** ISO 8601 timestamps with offset, GeoJSON (WGS 84) geometries, RFC 9457 errors.
* **Status:** contract only. Every endpoint except `/health` returns `501 Not Implemented`.
"""

TAGS: list[dict[str, Any]] = [
    {"name": "System", "description": "Health and time synchronization (SY-004)."},
    {"name": "Auth", "description": "Login, logout, current user (SY-002)."},
    {"name": "Patients", "description": "Patient registration and locations (PAT-001, SD-001)."},
    {"name": "Spatial", "description": "Areas, locations, patrol schedules, coverage, routing (SD-001 ... SD-006)."},
    {
        "name": "Graph & scheduling",
        "description": "Care requests, graph options and booking, appointments, graph exploration and sync "
        "(PAT-002, GFR-001 ... GFR-012, ADM-001).",
    },
    {"name": "Remote diagnosis", "description": "Diagnoses, evidence files, consent, access log (RD-001 ... RD-009)."},
    {"name": "Records management", "description": "Retention, destruction, signatures, privacy, backups (DM-001 ... DM-012)."},
    {"name": "Real-time", "description": "Traffic, alerts, dispatch, unavailability, notifications, plan log (RT-001 ... RT-013, SY-001)."},
    {"name": "Admin", "description": "Doctors, clinics, cars, crew, equipment, shifts, accounts (ADM-002, SY-002)."},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # Neither call connects yet; connections open on first use (so /docs works while DBs start).
    engine = create_db_engine(settings)
    app.state.db_engine = engine
    app.state.db_session_factory = create_session_factory(engine)
    app.state.graph_driver = create_graph_driver(settings)
    if settings.jwt_secret.get_secret_value().startswith("change-me"):
        log.warning("JWT_SECRET still has the .env.example placeholder; set a random value.")
    try:
        yield
    finally:
        app.state.graph_driver.close()
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        lifespan=lifespan,
        generate_unique_id_function=lambda route: route.name,
        swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
    )
    app.state.settings = settings
    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.api_prefix)
    app.mount("/api-test/assets", StaticFiles(directory=API_TEST_PAGE / "assets"), name="api-test-assets")

    @app.get("/api-test/", response_class=HTMLResponse, include_in_schema=False)
    def api_test_page() -> HTMLResponse:
        template = (API_TEST_PAGE / "index.html").read_text(encoding="utf-8")
        renderer = "neighborhood.js"
        neo4j_host = urlsplit(settings.neo4j_uri).hostname or ""
        if neo4j_host.endswith(".databases.neo4j.io") and (API_TEST_PAGE / "assets" / "neighborhood-nvl.js").is_file():
            renderer = "neighborhood-nvl.js"
        html = template.replace("__API_PREFIX__", escape(settings.api_prefix, quote=True))
        html = html.replace("__APP_TIMEZONE__", escape(settings.app_timezone, quote=True))
        return HTMLResponse(html.replace("__GRAPH_RENDERER__", renderer))

    app.openapi = lambda: _openapi(app)  # type: ignore[method-assign]
    return app


# ---------------------------------------------------------------- OpenAPI
def _openapi(app: FastAPI) -> dict[str, Any]:
    """FastAPI's spec, with error bodies declared as application/problem+json (RFC 9457)."""
    if app.openapi_schema is None:
        schema = FastAPI.openapi(app)
        for path_item in schema.get("paths", {}).values():
            for operation in path_item.values():
                for code, response in operation.get("responses", {}).items():
                    body = response.get("content", {}).get("application/json")
                    ref = (body or {}).get("schema", {}).get("$ref", "")
                    if code[:1] in "45" and ref.endswith("/ProblemDetail"):
                        response["content"] = {PROBLEM_MEDIA_TYPE: body}
    return app.openapi_schema  # type: ignore[return-value]


app = create_app()
