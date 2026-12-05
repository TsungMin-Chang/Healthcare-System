"""PostgreSQL repository for `ways`, `ways_vertices_pgr`, `live_edge_speed`, `tdx_section_map`.

Requirements: SD-003, SD-005, RT-001

pgRouting over the osm2pgrouting network: `pgr_dijkstraCostMatrix`, `pgr_TSP`,
`pgr_dijkstra`. Edge cost = length (SD-003) or travel time (SD-005).
`ways` / `ways_vertices_pgr` exist only after the road map is loaded (see README).
Written for pgRouting 3.4 (Supabase) and later.
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

# Edge queries for pgRouting. cost / reverse_cost: metres; cost_s / reverse_cost_s: seconds; -1 = one-way.
EDGES = {
    "length": "SELECT gid AS id, source, target, cost, reverse_cost FROM ways",
    "time": "SELECT gid AS id, source, target, cost_s AS cost, reverse_cost_s AS reverse_cost FROM ways",
}

# One path from pgr_dijkstra joined with the road segments it uses: metres, seconds and the line.
# An edge driven from target to source is reversed so the line runs in driving order.
PATH_SQL = """
WITH p AS (
  SELECT * FROM pgr_dijkstra(CAST(:edges AS text), CAST(:source AS bigint), CAST(:target AS bigint), true)
)
SELECT count(w.gid) AS edge_count,
       coalesce(sum(w.length_m), 0) AS meters,
       coalesce(sum(CASE WHEN p.node = w.source THEN w.cost_s ELSE w.reverse_cost_s END), 0) AS seconds,
       ST_AsGeoJSON(ST_MakeLine(array_agg(CASE WHEN p.node = w.source THEN w.the_geom ELSE ST_Reverse(w.the_geom) END
                                          ORDER BY p.seq)))::json AS geometry
  FROM p JOIN ways w ON w.gid = p.edge
"""


class RoutingRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def has_road_network(self) -> bool:
        return self.session.execute(
            text("SELECT to_regclass('public.ways') IS NOT NULL AND to_regclass('public.ways_vertices_pgr') IS NOT NULL")
        ).scalar_one()

    def nearest_vertex(self, lon: float, lat: float) -> int | None:
        """The road junction closest to the point (the point is 'snapped' to the network)."""
        return self.session.execute(
            text(
                "SELECT id FROM ways_vertices_pgr "
                "ORDER BY the_geom <-> ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) LIMIT 1"
            ),
            {"lon": lon, "lat": lat},
        ).scalar_one_or_none()

    def cost_matrix(self, vertex_ids: list[int], cost: str) -> list[Row]:
        """Road cost between every pair of junctions (undirected, as pgr_TSP needs)."""
        return list(
            self.session.execute(
                text(
                    "SELECT start_vid, end_vid, agg_cost FROM pgr_dijkstraCostMatrix("
                    "CAST(:edges AS text), CAST(:vids AS bigint[]), false)"
                ),
                {"edges": EDGES[cost], "vids": vertex_ids},
            ).all()
        )

    def tsp_order(self, vertex_ids: list[int], start_vid: int) -> list[int]:
        """Visit order from pgr_TSP over the road-distance matrix, starting at `start_vid`.

        pgr_TSP returns a closed tour (back to the start); the last node is dropped.
        """
        ids = ",".join(str(int(v)) for v in vertex_ids)
        matrix_sql = (
            f"SELECT start_vid, end_vid, agg_cost FROM pgr_dijkstraCostMatrix("
            f"'{EDGES['length']}', ARRAY[{ids}]::bigint[], false)"
        )
        nodes = [
            r.node
            for r in self.session.execute(
                text("SELECT seq, node FROM pgr_TSP(CAST(:m AS text), CAST(:start AS bigint)) ORDER BY seq"),
                {"m": matrix_sql, "start": start_vid},
            ).all()
        ]
        if len(nodes) > 1 and nodes[-1] == nodes[0]:
            nodes = nodes[:-1]
        return nodes

    def shortest_path(self, source: int, target: int, cost: str) -> Row | None:
        """The cheapest road path between two junctions, with its metres, seconds and GeoJSON line.

        None when no path exists. Same junction: 0 metres, no line.
        """
        row = self.session.execute(
            text(PATH_SQL), {"edges": EDGES[cost], "source": source, "target": target}
        ).one()
        if row.edge_count == 0 and source != target:
            return None
        return row
