"""PostgreSQL sides of graph read scopes, including rows not yet projected."""

from datetime import datetime
from json import dumps

from sqlalchemy import text

from app.repositories.postgres.base import PostgresRepository
from app.schemas.enums import slot_setting
from app.workers.outbox_sync import NODE_LINKS, PROJECTION, RELATIONSHIP_ENDPOINTS


DOCTOR_SCOPE = text("""
    WITH areas AS (
        SELECT a.area_id FROM area AS a
        JOIN location AS l ON l.location_id = :location_id AND ST_Covers(a.geom, l.geom)
    ), doctors AS (
        SELECT d.doctor_id, d.specialty_code, d.clinic_id
        FROM doctor AS d
        WHERE (CAST(:specialty AS text) IS NULL OR d.specialty_code = :specialty)
          AND (NOT CAST(:home_visit AS boolean) OR d.practice_area_id IN (SELECT area_id FROM areas))
    ), slots AS (
        SELECT s.slot_id, s.doctor_id, s.starts_at, s.ends_at
        FROM doctor_slot AS s JOIN doctors USING (doctor_id)
        WHERE s.slot_type = 'regular' AND s.starts_at >= :starts_at AND s.ends_at <= :ends_at
          AND (CAST(:slot_id AS bigint) IS NULL OR s.slot_id = :slot_id)
          AND (s.setting IS NULL OR s.setting = :setting)
    )
    SELECT 'patient:' || CAST(:patient_id AS int) AS key
    UNION ALL SELECT 'location:' || CAST(:location_id AS int)
    UNION ALL SELECT 'specialty:' || CAST(:specialty AS text)
    UNION ALL SELECT 'area:' || area_id FROM areas
    UNION ALL SELECT 'doctor:' || doctor_id FROM doctors
    UNION ALL SELECT 'clinic:' || clinic_id FROM doctors
    UNION ALL SELECT 'specialty:' || specialty_code FROM doctors
    UNION ALL SELECT 'doctor_slot:' || slot_id FROM slots
    UNION ALL SELECT 'diagnosis:' || diagnosis_id FROM diagnosis JOIN doctors USING (doctor_id)
        WHERE patient_id = :patient_id
    UNION ALL SELECT 'diagnosis_pair:' || doctor_id || ':' || CAST(:patient_id AS int) FROM doctors
    UNION ALL SELECT 'resource_unavailability:' || u.unavailability_id
        FROM resource_unavailability AS u
        WHERE EXISTS (
            SELECT 1 FROM slots AS s WHERE s.doctor_id = u.doctor_id
              AND u.starts_at < s.ends_at AND u.ends_at > s.starts_at
        )
    UNION ALL SELECT 'appointment:' || a.appointment_id FROM appointment AS a
        WHERE a.appointment_id = CAST(:appointment_id AS int)
           OR (a.status IN ('requested', 'confirmed') AND EXISTS (
               SELECT 1 FROM slots AS s
               WHERE s.slot_id = a.slot_id OR (
                   (s.doctor_id = a.doctor_id OR a.patient_id = :patient_id)
                   AND a.scheduled_start < s.ends_at AND a.scheduled_end > s.starts_at
               )
           ))
""")


FLEET_SCOPE = text("""
    WITH visits AS (
        SELECT * FROM jsonb_to_recordset(CAST(:visits AS jsonb)) AS visit(
            weekday integer, local_start time, local_end time,
            starts_at timestamptz, ends_at timestamptz, equipment_type text
        )
    ), schedules AS (
        SELECT s.patrol_schedule_id, s.patrol_car_id, s.area_id,
               v.starts_at, v.ends_at, v.equipment_type
        FROM patrol_schedule AS s JOIN area AS a USING (area_id)
        JOIN location AS l ON l.location_id = :location_id AND ST_Covers(a.geom, l.geom)
        JOIN visits AS v ON s.day_of_week = v.weekday
                       AND s.start_time <= v.local_start AND s.end_time >= v.local_end
        WHERE s.coverage_type = 'routine'
    ), shifts AS (
        SELECT c.assignment_id, c.crew_member_id
        FROM car_crew_assignment AS c JOIN schedules AS s USING (patrol_car_id)
        WHERE c.shift_start <= s.starts_at AND c.shift_end >= s.ends_at
    ), loadout AS (
        SELECT c.car_equipment_id, e.equipment_id
        FROM car_equipment AS c JOIN schedules AS s USING (patrol_car_id)
        JOIN equipment AS e USING (equipment_id)
        WHERE e.equipment_type = s.equipment_type
    )
    SELECT 'patrol_schedule:' || patrol_schedule_id AS key FROM schedules
    UNION ALL SELECT 'area:' || area_id FROM schedules
    UNION ALL SELECT 'patrol_car:' || patrol_car_id FROM schedules
    UNION ALL SELECT 'car_crew_assignment:' || assignment_id FROM shifts
    UNION ALL SELECT 'crew_member:' || crew_member_id FROM shifts
    UNION ALL SELECT 'car_equipment:' || car_equipment_id FROM loadout
    UNION ALL SELECT 'equipment:' || equipment_id FROM loadout
""")


def _graph_link_queries() -> list[str]:
    """Build undirected traversal inputs from the worker's relationship mappings."""
    node_tables = {label: table for table, (kind, label, _) in PROJECTION.items() if kind == "node"}
    queries = []
    for label, links in NODE_LINKS.items():
        table = node_tables[label]
        primary_key = PROJECTION[table][2]
        for foreign_key, kind, target in links:
            queries.append(
                f"SELECT '{table}:' || {primary_key}, '{target}:' || {foreign_key}, "
                f"'{kind}', NULL::text, NULL::timestamptz FROM {table}"
            )
    for table, (source, target) in RELATIONSHIP_ENDPOINTS.items():
        _, kind, primary_key = PROJECTION[table]
        date = "shift_start" if table == "car_crew_assignment" else "NULL::timestamptz"
        queries.append(
            f"SELECT '{source}:' || {PROJECTION[source][2]}, '{target}:' || {PROJECTION[target][2]}, "
            f"'{kind}', '{table}:' || {primary_key}, {date} FROM {table}"
        )
    queries.extend((
        """SELECT 'resource_unavailability:' || unavailability_id,
                  coalesce('doctor:' || doctor_id, 'patrol_car:' || patrol_car_id, 'crew_member:' || crew_member_id),
                  'HAS_UNAVAILABILITY', NULL, NULL FROM resource_unavailability""",
        """SELECT 'route:' || route_id,
                  coalesce('appointment:' || appointment_id, 'emergency_alert:' || alert_id),
                  'STOP', 'route_stop:' || route_stop_id, eta FROM route_stop""",
        """SELECT 'doctor:' || doctor_id, 'patient:' || patient_id,
                  'TREATED', 'diagnosis:' || diagnosis_id, NULL FROM diagnosis""",
        """SELECT DISTINCT 'doctor:' || doctor_id, 'patient:' || patient_id,
                  'TREATED', 'diagnosis_pair:' || doctor_id || ':' || patient_id, NULL::timestamptz FROM diagnosis""",
        """SELECT 'location:' || l.location_id, 'area:' || a.area_id, 'IN_AREA', NULL, NULL
           FROM location AS l JOIN area AS a ON ST_Covers(a.geom, l.geom)""",
        """SELECT 'traffic_event:' || t.traffic_event_id, 'route:' || r.route_id, 'AFFECTS', NULL, NULL
           FROM traffic_event AS t JOIN route AS r ON ST_Intersects(t.geom, r.geom)""",
    ))
    return queries


GRAPH_LINKS_SQL = "\nUNION ALL\n".join(_graph_link_queries())
NEIGHBORHOOD_SCOPE = text(f"""
    WITH dated_nodes(key, at) AS (
        SELECT 'appointment:' || appointment_id, scheduled_start FROM appointment
        UNION ALL SELECT 'doctor_slot:' || slot_id, starts_at FROM doctor_slot
        UNION ALL SELECT 'resource_unavailability:' || unavailability_id, starts_at FROM resource_unavailability
        UNION ALL SELECT 'emergency_alert:' || alert_id, reported_at FROM emergency_alert
        UNION ALL SELECT 'traffic_event:' || traffic_event_id, starts_at FROM traffic_event
    ), links(source, target, kind, event_key, at) AS (
        {GRAPH_LINKS_SQL}
    ), visible_links AS (
        SELECT links.* FROM links
        LEFT JOIN dated_nodes AS source_date ON source_date.key = links.source
        LEFT JOIN dated_nodes AS target_date ON target_date.key = links.target
        WHERE links.source IS NOT NULL AND links.target IS NOT NULL
          AND (CAST(:types AS text[]) IS NULL OR links.kind = ANY(:types))
          AND (NOT split_part(links.source, ':', 1) = ANY(:restricted) OR links.source = ANY(:allowed))
          AND (NOT split_part(links.target, ':', 1) = ANY(:restricted) OR links.target = ANY(:allowed))
          AND NOT EXISTS (
              SELECT 1 FROM (VALUES (links.at), (source_date.at), (target_date.at)) AS dates(at)
              WHERE dates.at < CAST(:starts_from AS timestamptz) OR dates.at >= CAST(:starts_before AS timestamptz)
          )
    ), first_hop AS (
        SELECT CASE WHEN source = :center THEN target ELSE source END AS neighbor, event_key
        FROM visible_links WHERE source = :center OR target = :center
    ), second_hop AS (
        SELECT CASE WHEN l.source = f.neighbor THEN l.target ELSE l.source END AS neighbor, l.event_key
        FROM (SELECT DISTINCT neighbor FROM first_hop) AS f
        JOIN visible_links AS l ON f.neighbor IN (l.source, l.target)
        WHERE :depth = 2
    )
    SELECT CAST(:center AS text) AS key
    UNION ALL SELECT neighbor FROM first_hop
    UNION ALL SELECT event_key FROM first_hop
    UNION ALL SELECT neighbor FROM second_hop
    UNION ALL SELECT event_key FROM second_hop
""")


class GraphScopeRepository(PostgresRepository):
    def doctor_keys(
        self, patient_id: int, location_id: int, specialty: str | None, starts_at: datetime, ends_at: datetime,
        *, slot_id: int | None, appointment_id: int | None, home_visit: bool = True,
    ) -> set[str]:
        keys = self.session.execute(DOCTOR_SCOPE, {
            "patient_id": patient_id, "location_id": location_id, "specialty": specialty,
            "home_visit": home_visit, "setting": slot_setting(home_visit),
            "starts_at": starts_at, "ends_at": ends_at, "slot_id": slot_id, "appointment_id": appointment_id,
        }).scalars()
        return {key for key in keys if key is not None}

    def fleet_keys(
        self, location_id: int, visits: set[tuple[datetime, datetime, str | None]],
    ) -> set[str]:
        if not visits:
            return set()
        windows = [
            {
                "weekday": starts_at.isoweekday() % 7, "local_start": starts_at.time().isoformat(),
                "local_end": ends_at.time().isoformat(), "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(), "equipment_type": equipment_type,
            }
            for starts_at, ends_at, equipment_type in visits
            if starts_at.date() == ends_at.date()
        ]
        return set(self.session.execute(FLEET_SCOPE, {
            "location_id": location_id, "visits": dumps(windows),
        }).scalars())

    def neighborhood_keys(
        self, center: str, depth: int, relationship_types: list[str] | None,
        starts_from: datetime | None, starts_before: datetime | None, allowed: dict[str, list[int]],
    ) -> set[str]:
        keys = self.session.execute(NEIGHBORHOOD_SCOPE, {
            "center": center, "depth": depth, "types": relationship_types,
            "starts_from": starts_from, "starts_before": starts_before,
            "restricted": list(allowed),
            "allowed": [f"{entity}:{source_id}" for entity, ids in allowed.items() for source_id in ids],
        }).scalars()
        return {key for key in keys if key is not None}
