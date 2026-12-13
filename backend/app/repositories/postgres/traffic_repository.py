"""PostgreSQL repository for `traffic_event`, `live_edge_speed`, `tdx_section_map`.

Requirements: RT-001, RT-002, RT-003, RT-004

Impacts (RT-004): an active event affects an active route when the route drives along a road
segment the event covers (see `routing_repository.EVENT_EDGES`). Without the road map loaded, when
the route passes within ~20 m of the event.
"""

import json
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.routing_repository import (
    EVENT_EDGES,
    LIVE_SPEED_MAX_AGE,
    NEAR,
)
from app.repositories.postgres.sql import fetch_page

ACTIVE = "e.starts_at <= now() AND (e.ends_at IS NULL OR e.ends_at > now())"
EVENT_SELECT = f"""
SELECT e.traffic_event_id, e.event_type, e.severity, e.is_blocked, e.cost_factor::float AS cost_factor,
       ST_AsGeoJSON(e.geom)::json AS geometry, e.starts_at, e.ends_at, e.source, e.external_id, e.reported_by,
       ({ACTIVE}) AS is_active, e.updated_at
  FROM traffic_event AS e"""

# Does route r drive along a segment that event e covers?
TOUCH_WITH_ROADS = f"""EXISTS (SELECT 1 FROM ({EVENT_EDGES}) AS ee JOIN ways AS w ON w.gid = ee.gid
                     WHERE ee.traffic_event_id = e.traffic_event_id
                       AND ST_DWithin(r.geom, ST_LineInterpolatePoint(w.the_geom, 0.5), {NEAR / 2}))"""
TOUCH_WITHOUT_ROADS = f"ST_DWithin(r.geom, e.geom, {NEAR})"


class TrafficRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ events (RT-002)
    def get(self, traffic_event_id: int) -> Row | None:
        return self.session.execute(
            text(f"{EVENT_SELECT} WHERE e.traffic_event_id = :id"), {"id": traffic_event_id}
        ).one_or_none()

    def search(self, active_only: bool, source: str | None, bbox: list[float] | None,
               limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if active_only:
            where.append(ACTIVE)
        if source is not None:
            where.append("e.source = :source")
            params["source"] = source
        if bbox is not None:
            where.append("e.geom && ST_MakeEnvelope(:x1, :y1, :x2, :y2, 4326)")
            params.update(x1=bbox[0], y1=bbox[1], x2=bbox[2], y2=bbox[3])
        return fetch_page(self.session, EVENT_SELECT, where, params, "e.starts_at DESC, e.traffic_event_id DESC",
                          limit, offset)

    def create(self, values: Mapping[str, Any], geojson: str) -> int:
        return self.session.execute(text("""
            INSERT INTO traffic_event (event_type, severity, is_blocked, cost_factor, geom, starts_at, ends_at,
                                       source, external_id, reported_by)
            VALUES (:event_type, :severity, :is_blocked, :cost_factor,
                    ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326), coalesce(:starts_at, now()), :ends_at,
                    :source, :external_id, :reported_by)
            RETURNING traffic_event_id
        """), {"starts_at": None, "external_id": None, "reported_by": None, **values, "geojson": geojson}).scalar_one()

    def update(self, traffic_event_id: int, values: Mapping[str, Any]) -> None:
        assignments = ", ".join(f"{column} = :{column}" for column in values)
        self.session.execute(
            text(f"UPDATE traffic_event SET {assignments}, updated_at = now() WHERE traffic_event_id = :_id"),
            {**values, "_id": traffic_event_id},
        )

    # ------------------------------------------------------------ impacts (RT-003, RT-004)
    def impacts(self, route_date: date, has_roads: bool, traffic_event_id: int | None = None) -> list[Row]:
        """Active events (or one event) with the active routes of `route_date` they touch, the cars,
        and the visits on those routes the car has not reached yet."""
        touch = TOUCH_WITH_ROADS if has_roads else TOUCH_WITHOUT_ROADS
        only = "AND e.traffic_event_id = :id" if traffic_event_id is not None else ""
        return list(self.session.execute(text(f"""
            SELECT e.traffic_event_id, e.event_type, e.is_blocked, e.ends_at, ST_AsGeoJSON(e.geom)::json AS geometry,
                   coalesce(array_agg(DISTINCT r.route_id) FILTER (WHERE r.route_id IS NOT NULL), '{{}}') AS route_ids,
                   coalesce(array_agg(DISTINCT r.patrol_car_id) FILTER (WHERE r.route_id IS NOT NULL), '{{}}') AS car_ids,
                   coalesce(array_agg(DISTINCT s.appointment_id) FILTER (WHERE s.appointment_id IS NOT NULL), '{{}}')
                       AS appointment_ids
              FROM traffic_event AS e
              LEFT JOIN route AS r ON r.is_active AND r.route_date = :d AND r.geom IS NOT NULL AND {touch}
              LEFT JOIN route_stop AS s ON s.route_id = r.route_id AND s.arrived_at IS NULL
                    AND EXISTS (SELECT 1 FROM appointment a WHERE a.appointment_id = s.appointment_id
                                   AND a.status IN ('requested', 'confirmed'))
             WHERE {ACTIVE} {only}
             GROUP BY e.traffic_event_id
             ORDER BY e.traffic_event_id
        """), {"d": route_date, "id": traffic_event_id}).all())

    # ------------------------------------------------------------ live feed (RT-001)
    def feed_counts(self) -> Row:
        return self.session.execute(text(f"""
            SELECT (SELECT max(observed_at) FROM live_edge_speed WHERE source = 'tdx') AS last_observed_at,
                   (SELECT count(*) FROM live_edge_speed
                     WHERE observed_at > now() - interval '{LIVE_SPEED_MAX_AGE}') AS edges_with_live_speed,
                   (SELECT count(*) FROM traffic_event AS e WHERE e.source = 'tdx' AND {ACTIVE}) AS active_tdx_events
        """)).one()

    def section_map(self) -> dict[str, list[int]]:
        """TDX detector or section id -> road segments (`tdx_section_map`)."""
        mapping: dict[str, list[int]] = {}
        for row in self.session.execute(text("SELECT tdx_section_id, way_gid FROM tdx_section_map")).all():
            mapping.setdefault(row.tdx_section_id, []).append(row.way_gid)
        return mapping

    def save_section_map(self, pairs: list[tuple[str, int]]) -> None:
        if not pairs:
            return
        self.session.execute(text("""
            INSERT INTO tdx_section_map (tdx_section_id, way_gid)
            SELECT x ->> 's', (x ->> 'g')::bigint FROM jsonb_array_elements(CAST(:rows AS jsonb)) AS x
            ON CONFLICT DO NOTHING
        """), {"rows": json.dumps([{"s": s, "g": g} for s, g in pairs])})

    def save_speeds(self, speeds: Mapping[int, float], observed_at: datetime) -> int:
        if not speeds:
            return 0
        self.session.execute(text("""
            INSERT INTO live_edge_speed (way_gid, speed_kmh, observed_at, source)
            SELECT (x ->> 'gid')::bigint, (x ->> 'kmh')::numeric, :t, 'tdx'
              FROM jsonb_array_elements(CAST(:rows AS jsonb)) AS x
            ON CONFLICT (way_gid) DO UPDATE
               SET speed_kmh = excluded.speed_kmh, observed_at = excluded.observed_at, source = 'tdx', updated_at = now()
        """), {"t": observed_at, "rows": json.dumps([{"gid": g, "kmh": round(k, 1)} for g, k in speeds.items()])})
        return len(speeds)
