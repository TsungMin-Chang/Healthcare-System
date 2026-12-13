"""PostgreSQL repository for `ways`, `ways_vertices_pgr`, `live_edge_speed`, `tdx_section_map`.

Requirements: SD-003, SD-005, RT-001, RT-002, RT-003

pgRouting over the osm2pgrouting network: `pgr_dijkstraCostMatrix`, `pgr_TSP`,
`pgr_dijkstra`. Edge cost = length (SD-003) or travel time (SD-005).
`ways` / `ways_vertices_pgr` exist only after the road map is loaded (see README).
Written for pgRouting 3.4 (Supabase) and later.

Live costs (RT-001 ... RT-003): every query reads the edges through `LIVE_WAYS`:
* a recent live speed (`live_edge_speed`, TDX) replaces the static travel time of that edge;
* an active traffic event (`traffic_event`) that is blocked removes the edge (cost -1 = no edge);
  one that is only slow multiplies its travel time by `cost_factor`.
An event covers an edge when the middle of the edge lies within ~20 m of the event's geometry
(a point event is saved as its nearest road segment), so crossing roads stay open.
Without live speeds or events the costs are the static ones from the map.
"""

import json

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

LIVE_SPEED_MAX_AGE = "15 minutes"   # older TDX speeds are ignored (three fetch intervals)
NEAR = 0.0002                        # ~20 m in degrees at Hsinchu's latitude

# Edges of traffic events active now: (gid, blocked, cost_factor). Used for costs and for RT-004.
EVENT_EDGES = f"""
SELECT w.gid, e.traffic_event_id, e.is_blocked, e.cost_factor
  FROM traffic_event AS e
  JOIN ways AS w ON ST_DWithin(w.the_geom, e.geom, {NEAR})
                AND ST_DWithin(ST_LineInterpolatePoint(w.the_geom, 0.5), e.geom, {NEAR})
 WHERE e.starts_at <= now() AND (e.ends_at IS NULL OR e.ends_at > now())"""

# Every edge with its live costs. cost / reverse_cost: metres; cost_s / reverse_cost_s: seconds; -1 = no travel.
LIVE_WAYS = f"""
SELECT w.gid, w.source, w.target, w.length_m, w.the_geom,
       CASE WHEN t.blocked THEN -1 ELSE w.cost END AS cost,
       CASE WHEN t.blocked THEN -1 ELSE w.reverse_cost END AS reverse_cost,
       CASE WHEN t.blocked OR w.cost_s < 0 THEN -1
            ELSE coalesce(w.length_m / (l.speed_kmh / 3.6), w.cost_s) * coalesce(t.factor, 1) END AS cost_s,
       CASE WHEN t.blocked OR w.reverse_cost_s < 0 THEN -1
            ELSE coalesce(w.length_m / (l.speed_kmh / 3.6), w.reverse_cost_s) * coalesce(t.factor, 1) END AS reverse_cost_s
  FROM ways AS w
  LEFT JOIN live_edge_speed AS l
         ON l.way_gid = w.gid AND l.speed_kmh > 0 AND l.observed_at > now() - interval '{LIVE_SPEED_MAX_AGE}'
  LEFT JOIN (SELECT gid, bool_or(is_blocked) AS blocked, max(cost_factor) AS factor
               FROM ({EVENT_EDGES}) AS ev GROUP BY gid) AS t ON t.gid = w.gid"""

# Edge queries for pgRouting (the text pgRouting runs for each call).
EDGES = {
    "length": f"SELECT gid AS id, source, target, cost, reverse_cost FROM ({LIVE_WAYS}) AS lw",
    "time": f"SELECT gid AS id, source, target, cost_s AS cost, reverse_cost_s AS reverse_cost FROM ({LIVE_WAYS}) AS lw",
}

# One path from pgr_dijkstra joined with the road segments it uses: metres, seconds and the line.
# An edge driven from target to source is reversed so the line runs in driving order.
# Seconds use the live travel time of each edge (RT-001), so ETAs follow the traffic.
PATH_SQL = f"""
WITH p AS (
  SELECT * FROM pgr_dijkstra(CAST(:edges AS text), CAST(:source AS bigint), CAST(:target AS bigint), true)
), w AS ({LIVE_WAYS})
SELECT count(w.gid) AS edge_count,
       coalesce(sum(w.length_m), 0) AS meters,
       coalesce(sum(CASE WHEN p.node = w.source THEN w.cost_s ELSE w.reverse_cost_s END), 0) AS seconds,
       ST_AsGeoJSON(ST_MakeLine(array_agg(CASE WHEN p.node = w.source THEN w.the_geom ELSE ST_Reverse(w.the_geom) END
                                          ORDER BY p.seq)))::json AS geometry
  FROM p JOIN w ON w.gid = p.edge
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
        edges = EDGES["length"].replace("'", "''")   # quoted inside the matrix query text
        matrix_sql = (
            f"SELECT start_vid, end_vid, agg_cost FROM pgr_dijkstraCostMatrix("
            f"'{edges}', ARRAY[{ids}]::bigint[], false)"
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

    # ------------------------------------------------------------ live traffic (RT-001 ... RT-004)
    def has_live_traffic(self) -> bool:
        """Are recent live speeds or active traffic events changing any cost? (SD-005 `uses_live_traffic`)"""
        return self.session.execute(text(f"""
            SELECT EXISTS (SELECT 1 FROM live_edge_speed WHERE observed_at > now() - interval '{LIVE_SPEED_MAX_AGE}')
                OR EXISTS (SELECT 1 FROM traffic_event WHERE starts_at <= now() AND (ends_at IS NULL OR ends_at > now()))
        """)).scalar_one()

    def nearest_segment(self, lon: float, lat: float) -> Row | None:
        """The road segment closest to a point, as GeoJSON (a point event is saved as its segment, RT-002)."""
        return self.session.execute(text(f"""
            SELECT gid, ST_AsGeoJSON(the_geom) AS geojson,
                   ST_DWithin(the_geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), {NEAR} * 5) AS near
              FROM ways ORDER BY the_geom <-> ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) LIMIT 1
        """), {"lon": lon, "lat": lat}).one_or_none()

    def match_detectors(self, detectors: list[tuple[str, float, float]], max_meters: float,
                        motorway: bool) -> list[tuple[str, int]]:
        """TDX detectors (id, lon, lat) -> the up to 2 nearest road segments within `max_meters` (RT-001),
        in one query. Freeway detectors match motorway segments only; others never match a motorway.
        Detectors outside the road map match nothing."""
        if not detectors:
            return []
        kind = "IN" if motorway else "NOT IN"
        rows = self.session.execute(text(f"""
            SELECT d.id, s.gid
              FROM jsonb_to_recordset(CAST(:detectors AS jsonb)) AS d(id text, lon float8, lat float8)
              CROSS JOIN LATERAL (
                    SELECT w.gid FROM ways AS w
                     WHERE w.highway {kind} ('motorway', 'motorway_link')
                       AND ST_DWithin(w.the_geom, ST_SetSRID(ST_MakePoint(d.lon, d.lat), 4326), 0.001)
                       AND ST_DWithin(w.the_geom::geography, ST_SetSRID(ST_MakePoint(d.lon, d.lat), 4326)::geography, :m)
                     ORDER BY w.the_geom <-> ST_SetSRID(ST_MakePoint(d.lon, d.lat), 4326) LIMIT 2) AS s
        """), {"detectors": json.dumps([{"id": i, "lon": x, "lat": y} for i, x, y in detectors]), "m": max_meters})
        return [(r.id, r.gid) for r in rows]
