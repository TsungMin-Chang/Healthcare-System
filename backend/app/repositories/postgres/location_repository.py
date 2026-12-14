"""PostgreSQL repository for `location`.

Requirements: SD-001

Points are stored as geometry(Point, 4326). The service checks that a point is inside the
study region (`app.core.region`) before calling `create`.
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

LOCATION_COLUMNS = "location_id, address, location_type, ST_AsGeoJSON(geom)::json AS geometry, updated_at"


class LocationRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, location_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {LOCATION_COLUMNS} FROM location WHERE location_id = :id"), {"id": location_id}
        ).one_or_none()

    def create(self, address: str | None, location_type: str, lon: float, lat: float) -> Row:
        return self.session.execute(
            text(
                "INSERT INTO location (address, location_type, geom) "
                "VALUES (:address, :location_type, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) "
                f"RETURNING {LOCATION_COLUMNS}"
            ),
            {"address": address, "location_type": location_type, "lon": lon, "lat": lat},
        ).one()
