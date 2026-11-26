"""PostgreSQL repository for `ways`, `ways_vertices_pgr`, `live_edge_speed`, `tdx_section_map`.

Requirements: SD-003, SD-005, RT-001

pgRouting over the osm2pgrouting network: `pgr_dijkstraCostMatrix`, `pgr_TSP`,
`pgr_dijkstra`. Edge cost = length (SD-003) or travel time with live speeds and
`traffic_event` factors (SD-005). `ways` / `ways_vertices_pgr` exist only after the OSM
import (see README).
"""

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class RoutingRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def nearest_vertex(self, lon: float, lat: float) -> int | None:
        raise NotImplementedError

    def cost_matrix(self, vertex_ids: list[int], cost: str) -> list[Row]:
        raise NotImplementedError

    def tsp_order(self, vertex_ids: list[int], start_vid: int) -> list[int]:
        raise NotImplementedError

    def shortest_path(self, source: int, target: int, cost: str) -> Row | None:
        raise NotImplementedError
