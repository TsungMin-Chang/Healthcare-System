"""Base class for PostgreSQL repositories (one per aggregate)."""

from sqlalchemy.orm import Session


class PostgresRepository:
    """Holds the request's session. Repositories read and write rows; they never commit.

    Use SQLAlchemy Core / `text()` with bound parameters. Geometries go in and out as
    GeoJSON: `ST_GeomFromGeoJSON(:geojson)` / `ST_AsGeoJSON(geom)::json`.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
