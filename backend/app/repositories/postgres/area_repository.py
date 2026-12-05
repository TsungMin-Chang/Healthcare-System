"""PostgreSQL repository for `area`.

Requirements: SD-001, SD-002, SD-006

Coverage uses `ST_Covers(area.geom, location.geom)` with the GiST index on `area.geom`.
Boundaries go in as GeoJSON and are stored as MultiPolygon (`ST_Multi`).
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, update_row

AREA_COLUMNS = (
    "area_id, area_name, area_type, required_from, required_to, ST_AsGeoJSON(geom)::json AS geometry, updated_at"
)
AREA_GEOM_SQL = "ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326))"


class AreaRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, area_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {AREA_COLUMNS} FROM area WHERE area_id = :id"), {"id": area_id}
        ).one_or_none()

    def search(self, area_type: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if area_type:
            where.append("area_type = :area_type")
            params["area_type"] = area_type
        return fetch_page(self.session, f"SELECT {AREA_COLUMNS} FROM area", where, params, "area_id", limit, offset)

    def geometry_problem(self, geojson: str) -> str | None:
        """None when the polygon is valid, otherwise PostGIS's reason (ST_IsValidReason)."""
        row = self.session.execute(
            text(f"SELECT ST_IsValid(g) AS ok, ST_IsValidReason(g) AS reason FROM (SELECT {AREA_GEOM_SQL} AS g) AS x"),
            {"geojson": geojson},
        ).one()
        return None if row.ok else row.reason

    def create(self, values: Mapping[str, Any], geojson: str) -> Row:
        return self.session.execute(
            text(
                "INSERT INTO area (area_name, area_type, required_from, required_to, geom) "
                f"VALUES (:area_name, :area_type, :required_from, :required_to, {AREA_GEOM_SQL}) "
                f"RETURNING {AREA_COLUMNS}"
            ),
            {**values, "geojson": geojson},
        ).one()

    def update(self, area_id: int, values: Mapping[str, Any], geojson: str | None) -> Row | None:
        extra = {"geom": AREA_GEOM_SQL} if geojson else None
        params = {"geojson": geojson} if geojson else None
        return update_row(self.session, "area", "area_id", area_id, values, AREA_COLUMNS, extra, params)

    def areas_covering(self, lon: float, lat: float) -> list[Row]:
        """Every area (patrol and practice) whose boundary covers the point (SD-002)."""
        return list(
            self.session.execute(
                text(
                    f"SELECT {AREA_COLUMNS} FROM area "
                    "WHERE ST_Covers(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) "
                    "ORDER BY area_type, area_id"
                ),
                {"lon": lon, "lat": lat},
            ).all()
        )
