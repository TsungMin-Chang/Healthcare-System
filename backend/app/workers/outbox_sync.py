"""Outbox sync worker: PostgreSQL -> Neo4j (GFR-001 ... GFR-005).

Design (design/database_design.md section 3):
1. Triggers write `(entity, entity_id, op)` to `graph_sync_outbox` in the same transaction
   as the source change, so only committed changes reach the graph.
2. This worker claims pending rows in `event_id` order (`FOR UPDATE SKIP LOCKED`),
   re-reads the *current* PostgreSQL row by id, and MERGEs it into Neo4j keyed on the
   PostgreSQL primary key. Replays are harmless (idempotent).
3. Spatial relationships are computed in PostGIS during sync: IN_AREA (`ST_Covers`) when a
   location or area changes, AFFECTS (`ST_Intersects`) when a traffic event or route changes.
4. TREATED is recomputed from `diagnosis` (ids and dates only).
5. Failures: the row becomes `failed` with `attempts` and `last_error`, retried with backoff.

Run: `python -m app.workers outbox` (compose service `outbox-worker`, profile `workers`).
"""

import logging
import signal
import time
from json import loads
from types import FrameType
from typing import Any

from neo4j import Driver
from neo4j.exceptions import DriverError, Neo4jError
from neo4j.spatial import WGS84Point
from sqlalchemy import Connection, Engine, bindparam, text

from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.graph import create_graph_driver
from app.repositories.graph.projection_repository import NodeLink, ProjectionGraphRepository

log = logging.getLogger(__name__)
TREATED_PAIR_ENTITY = "diagnosis_pair"
REPAIR_INVALID_KEY = "repair_invalid_graph_key"
REPAIR_EDGE_SHAPE = "repair_invalid_edge_shape"
REPAIR_DUPLICATE_NODE = "repair_duplicate_graph_node"
REPAIR_ENTITIES = (REPAIR_INVALID_KEY, REPAIR_EDGE_SHAPE, REPAIR_DUPLICATE_NODE)

# outbox `entity` (= PostgreSQL table with a sync trigger) -> how it appears in Neo4j.
# ("node", label, key) or ("rel", relationship type, key). Keep in sync with design/model.py.
PROJECTION: dict[str, tuple[str, str, str]] = {
    # nodes
    "specialty": ("node", "Specialty", "specialty_code"),
    "area": ("node", "Area", "area_id"),
    "location": ("node", "Location", "location_id"),
    "clinic": ("node", "Clinic", "clinic_id"),
    "patient": ("node", "Patient", "patient_id"),
    "doctor": ("node", "Doctor", "doctor_id"),
    "crew_member": ("node", "CrewMember", "crew_member_id"),
    "equipment": ("node", "Equipment", "equipment_id"),
    "patrol_car": ("node", "PatrolCar", "patrol_car_id"),
    "doctor_slot": ("node", "TimeSlot", "slot_id"),
    "resource_unavailability": ("node", "Unavailability", "unavailability_id"),
    "appointment": ("node", "Appointment", "appointment_id"),
    "emergency_alert": ("node", "EmergencyAlert", "alert_id"),
    "route": ("node", "Route", "route_id"),
    "traffic_event": ("node", "TrafficEvent", "traffic_event_id"),
    # relationships
    "patient_location": ("rel", "LIVES_AT", "patient_location_id"),
    "patrol_schedule": ("rel", "COVERS", "patrol_schedule_id"),
    "car_crew_assignment": ("rel", "STAFFED_BY", "assignment_id"),
    "car_equipment": ("rel", "CARRIES", "car_equipment_id"),
    "dispatch": ("rel", "DISPATCHED", "dispatch_id"),
    "route_stop": ("rel", "STOP", "route_stop_id"),
    "diagnosis": ("rel", "TREATED", "diagnosis_id"),  # aggregated per (doctor, patient)
}

# Only tables with an implemented source query are claimed by the worker.
SOURCE_QUERIES = {
    "specialty": (
        str,
        text("""
            SELECT specialty_code, name, required_equipment_type
            FROM specialty
            WHERE specialty_code = :source_id
        """),
    ),
    "area": (
        int,
        text("""
            SELECT a.area_id, a.area_name, a.area_type,
                   ARRAY(
                       SELECT l.location_id
                       FROM location AS l
                       WHERE ST_Covers(a.geom, l.geom)
                   ) AS covered_ids
            FROM area AS a
            WHERE a.area_id = :source_id
        """),
    ),
    "location": (
        int,
        text("""
            SELECT l.location_id, l.location_type,
                   ST_X(l.geom) AS longitude, ST_Y(l.geom) AS latitude,
                   ARRAY(
                       SELECT a.area_id
                       FROM area AS a
                       WHERE ST_Covers(a.geom, l.geom)
                   ) AS covered_ids
            FROM location AS l
            WHERE l.location_id = :source_id
        """),
    ),
    "clinic": (
        int,
        text("""
            SELECT clinic_id, name, location_id
            FROM clinic
            WHERE clinic_id = :source_id
        """),
    ),
    "patient": (
        int,
        text("""
            SELECT patient_id, EXTRACT(YEAR FROM birth_date)::integer AS birth_year
            FROM patient
            WHERE patient_id = :source_id
        """),
    ),
    "doctor": (
        int,
        text("""
            SELECT doctor_id, full_name, specialty_code, clinic_id, practice_area_id
            FROM doctor
            WHERE doctor_id = :source_id
        """),
    ),
    "patrol_car": (
        int,
        text("""
            SELECT patrol_car_id, plate_number, status, depot_location_id
            FROM patrol_car
            WHERE patrol_car_id = :source_id
        """),
    ),
    "crew_member": (
        int,
        text("""
            SELECT crew_member_id, role, status
            FROM crew_member
            WHERE crew_member_id = :source_id
        """),
    ),
    "equipment": (
        int,
        text("""
            SELECT equipment_id, name, equipment_type
            FROM equipment
            WHERE equipment_id = :source_id
        """),
    ),
    "doctor_slot": (
        int,
        text("""
            SELECT slot_id, doctor_id, starts_at, ends_at, slot_type, setting, patrol_car_id
            FROM doctor_slot
            WHERE slot_id = :source_id
        """),
    ),
    "resource_unavailability": (
        int,
        text("""
            SELECT unavailability_id, starts_at, ends_at,
                   CASE
                       WHEN doctor_id IS NOT NULL THEN 'doctor'
                       WHEN patrol_car_id IS NOT NULL THEN 'patrol_car'
                       ELSE 'crew_member'
                   END AS owner_entity,
                   COALESCE(doctor_id, patrol_car_id, crew_member_id) AS owner_id
            FROM resource_unavailability
            WHERE unavailability_id = :source_id
        """),
    ),
    "appointment": (
        int,
        text("""
            SELECT appointment_id, patient_id, doctor_id, patrol_car_id, location_id, slot_id,
                   scheduled_start, scheduled_end, modality, status, triage_level
            FROM appointment
            WHERE appointment_id = :source_id
        """),
    ),
    "emergency_alert": (
        int,
        text("""
            SELECT alert_id, patient_id, location_id, assigned_doctor_id, urgency_level, status, reported_at
            FROM emergency_alert WHERE alert_id = :source_id
        """),
    ),
    "route": (
        int,
        text("""
            SELECT r.route_id, r.patrol_car_id, r.route_date, r.version, r.is_active, r.reason,
                   ARRAY(SELECT t.traffic_event_id FROM traffic_event AS t
                         WHERE ST_Intersects(t.geom, r.geom)) AS affected_ids
            FROM route AS r WHERE r.route_id = :source_id
        """),
    ),
    "traffic_event": (
        int,
        text("""
            SELECT t.traffic_event_id, t.event_type, t.is_blocked, t.starts_at, t.ends_at,
                   ARRAY(SELECT r.route_id FROM route AS r
                         WHERE ST_Intersects(t.geom, r.geom)) AS affected_ids
            FROM traffic_event AS t WHERE t.traffic_event_id = :source_id
        """),
    ),
    "dispatch": (
        int,
        text("""
            SELECT dispatch_id, alert_id, patrol_car_id, status, est_minutes::double precision AS est_minutes
            FROM dispatch WHERE dispatch_id = :source_id
        """),
    ),
    "route_stop": (
        int,
        text("""
            SELECT route_stop_id, route_id, appointment_id, alert_id, stop_seq, eta
            FROM route_stop WHERE route_stop_id = :source_id
        """),
    ),
    "diagnosis": (
        int,
        text("SELECT doctor_id, patient_id FROM diagnosis WHERE diagnosis_id = :source_id"),
    ),
    "patient_location": (
        int,
        text("""
            SELECT patient_location_id, patient_id, location_id, is_primary, valid_from, valid_to
            FROM patient_location
            WHERE patient_location_id = :source_id
        """),
    ),
    "patrol_schedule": (
        int,
        text("""
            SELECT patrol_schedule_id, patrol_car_id, area_id, day_of_week, start_time, end_time, coverage_type
            FROM patrol_schedule
            WHERE patrol_schedule_id = :source_id
        """),
    ),
    "car_crew_assignment": (
        int,
        text("""
            SELECT assignment_id, patrol_car_id, crew_member_id, shift_start, shift_end
            FROM car_crew_assignment
            WHERE assignment_id = :source_id
        """),
    ),
    "car_equipment": (
        int,
        text("""
            SELECT car_equipment_id, patrol_car_id, equipment_id, quantity, status, expiration_date
            FROM car_equipment
            WHERE car_equipment_id = :source_id
        """),
    ),
}

RELATIONSHIP_ENDPOINTS = {
    "patient_location": ("patient", "location"),
    "patrol_schedule": ("patrol_car", "area"),
    "car_crew_assignment": ("patrol_car", "crew_member"),
    "car_equipment": ("patrol_car", "equipment"),
    "dispatch": ("emergency_alert", "patrol_car"),
}

NODE_LINKS = {
    "Clinic": (("location_id", "AT", "location"),),
    "Doctor": (
        ("clinic_id", "WORKS_AT", "clinic"),
        ("specialty_code", "HAS_SPECIALTY", "specialty"),
        ("practice_area_id", "PRACTICES_IN", "area"),
    ),
    "TimeSlot": (("doctor_id", "HAS_SLOT", "doctor"), ("patrol_car_id", "IN_CAR", "patrol_car")),
    "PatrolCar": (("depot_location_id", "BASED_AT", "location"),),
    "Route": (("patrol_car_id", "DRIVEN_BY", "patrol_car"),),
    "EmergencyAlert": (
        ("patient_id", "FOR", "patient"),
        ("location_id", "AT", "location"),
        ("assigned_doctor_id", "ASSIGNED_TO", "doctor"),   # GFR-013
    ),
    "Appointment": (
        ("patient_id", "FOR", "patient"),
        ("doctor_id", "WITH", "doctor"),
        ("slot_id", "USES", "doctor_slot"),
        ("patrol_car_id", "SERVED_BY", "patrol_car"),
        ("location_id", "AT", "location"),
    ),
}


def link_is_incoming(relationship_type: str) -> bool:
    """NODE_LINKS point from the node to its target, except Doctor-HAS_SLOT->TimeSlot."""
    return relationship_type == "HAS_SLOT"


def projection_key_type(entity: str) -> str:
    return "STRING" if entity == "specialty" else "INTEGER"


DERIVED_EDGE_SHAPES: dict[str, list[list[str]]] = {
    "AFFECTS": [["TrafficEvent", "Route"]],
    "IN_AREA": [["Location", "Area"]],
    "TREATED": [["Doctor", "Patient"]],
    "HAS_UNAVAILABILITY": [[owner, "Unavailability"] for owner in ("Doctor", "PatrolCar", "CrewMember")],
}
for owner, _links in NODE_LINKS.items():
    for _, _relationship, _target in _links:
        target = PROJECTION[_target][1]
        DERIVED_EDGE_SHAPES.setdefault(_relationship, []).append(
            [target, owner] if link_is_incoming(_relationship) else [owner, target]
        )


class OutboxSyncWorker:
    def __init__(self, engine: Engine, driver: Driver, settings: Settings) -> None:
        self._engine = engine
        self._projection = ProjectionGraphRepository(driver, settings.neo4j_database)
        self._settings = settings
        self._stopping = False

    def stop(self, *_: object) -> None:
        self._stopping = True

    def run_forever(self) -> None:
        while not self._stopping:
            processed = self.process_batch()
            if processed == 0:
                time.sleep(self._settings.outbox_poll_seconds)

    @staticmethod
    def _node_links(label: str, properties: dict[str, Any]) -> list[NodeLink]:
        if label == "Unavailability":
            _, owner_label, owner_key = PROJECTION[properties.pop("owner_entity")]
            owner_id = properties.pop("owner_id")
            return [NodeLink("HAS_UNAVAILABILITY", owner_label, owner_key, owner_id, incoming=True)]

        links = []
        for column, relationship_type, target_entity in NODE_LINKS.get(label, ()):
            _, target_label, target_key = PROJECTION[target_entity]
            target_id = properties[column] if column == "specialty_code" else properties.pop(column)
            links.append(NodeLink(relationship_type, target_label, target_key, target_id, incoming=link_is_incoming(relationship_type)))
        return links

    def _upsert_node(self, label: str, key: str, properties: dict[str, Any]) -> str | None:
        covered_ids = properties.pop("covered_ids", None)
        affected_ids = properties.pop("affected_ids", None)
        if covered_ids is None:
            links = self._node_links(label, properties)
            missing = self._projection.upsert_node(label, key, properties, links)
            if affected_ids is not None:
                linked = self._projection.replace_spatial_edges(label, key, properties[key], affected_ids)
                if len(affected_ids) != linked:
                    missing.append("AFFECTS")
            if missing:
                return f"Missing Neo4j endpoints: {', '.join(missing)}"
            return None

        if label == "Location":
            longitude = properties.pop("longitude")
            latitude = properties.pop("latitude")
            properties["point"] = (
                WGS84Point((longitude, latitude))
                if longitude is not None and latitude is not None
                else None
            )

        linked = self._projection.upsert_spatial_node(label, key, properties, covered_ids)
        missing = len(covered_ids) - linked
        if missing:
            return f"{missing} IN_AREA endpoint(s) have not been projected to Neo4j yet"
        return None

    def _sync_relationship_row(self, entity: str, source_id: int, row: dict[str, Any] | None) -> str | None:
        _, rel_type, key = PROJECTION[entity]
        if row is None:
            self._projection.delete_relationship_row(rel_type, key, source_id)
        else:
            if entity == "route_stop":
                target_entity = "appointment" if row["appointment_id"] is not None else "emergency_alert"
                unused_column = "alert_id" if target_entity == "appointment" else "appointment_id"
                row.pop(unused_column)
                if row[PROJECTION[target_entity][2]] is None:
                    self._projection.delete_relationship_row(rel_type, key, source_id)
                    return None
                source_entity = "route"
            else:
                source_entity, target_entity = RELATIONSHIP_ENDPOINTS[entity]
            _, source_label, source_key = PROJECTION[source_entity]
            _, target_label, target_key = PROJECTION[target_entity]
            if not self._projection.upsert_relationship_row(
                rel_type, key, row, source=(source_label, source_key), target=(target_label, target_key),
            ):
                return f"Missing Neo4j endpoint for {rel_type}"
        return None

    def process_batch(self) -> int:
        """Claim up to `outbox_batch_size` events, apply each distinct key once, mark done/failed. Returns the count."""
        with self._engine.begin() as pg:
            events = pg.execute(
                text("""
                    SELECT event_id, entity, entity_id
                    FROM graph_sync_outbox
                    WHERE entity IN :supported_entities
                      AND (
                          status = 'pending'
                          OR (status = 'failed' AND attempts < 5
                              AND processed_at <= now() - interval '30 seconds')
                      )
                    ORDER BY event_id
                    LIMIT :batch_size
                    FOR UPDATE SKIP LOCKED
                """).bindparams(bindparam("supported_entities", expanding=True)),
                {
                    "supported_entities": [*SOURCE_QUERIES, TREATED_PAIR_ENTITY, *REPAIR_ENTITIES],
                    "batch_size": self._settings.outbox_batch_size,
                },
            ).mappings().all()

            if not events:
                return 0

            # Collapse repeats: the worker re-reads the *current* source row, so applying one key once
            # covers every event for it that is visible now. Pending repeats of the same keys further down
            # the queue are claimed too (they are committed, hence seen by the reads below).
            event_ids: dict[tuple[str, str], list[int]] = {}
            for event in events:
                event_ids.setdefault((event["entity"], event["entity_id"]), []).append(event["event_id"])
            entities = [entity for entity, _ in event_ids]
            entity_ids = [entity_id for _, entity_id in event_ids]
            claimed = {event["event_id"] for event in events}
            for repeat in pg.execute(
                text("""
                    SELECT o.event_id, o.entity, o.entity_id
                    FROM graph_sync_outbox AS o
                    JOIN unnest(CAST(:entities AS text[]), CAST(:entity_ids AS text[])) AS k(entity, entity_id)
                      ON o.entity = k.entity AND o.entity_id = k.entity_id
                    WHERE o.status = 'pending'
                    ORDER BY o.event_id
                    FOR UPDATE OF o SKIP LOCKED
                """),
                {"entities": entities, "entity_ids": entity_ids},
            ).mappings():
                if repeat["event_id"] not in claimed:
                    event_ids[(repeat["entity"], repeat["entity_id"])].append(repeat["event_id"])

            done: list[int] = []
            failed: list[tuple[int, str]] = []
            for (entity, entity_id), ids in event_ids.items():  # first-seen order = event_id order
                try:
                    error = self._apply_event(pg, entity, entity_id)
                except (DriverError, Neo4jError, KeyError, TypeError, ValueError) as exc:
                    error = str(exc)[:500]
                ids.sort()
                if error is None:
                    done.extend(ids)
                else:  # the newest event carries the failure and its retry; the older ones are covered by it
                    done.extend(ids[:-1])
                    failed.append((ids[-1], error))

            if done:
                pg.execute(
                    text("""
                        UPDATE graph_sync_outbox
                        SET status = 'done', attempts = attempts + 1,
                            last_error = NULL, processed_at = clock_timestamp()
                        WHERE event_id = ANY(:ids)
                    """),
                    {"ids": done},
                )
            for event_id, error in failed:
                pg.execute(
                    text("""
                        UPDATE graph_sync_outbox
                        SET status = 'failed', attempts = attempts + 1,
                            last_error = :error, processed_at = clock_timestamp()
                        WHERE event_id = :event_id
                    """),
                    {"error": error, "event_id": event_id},
                )

            return len(done) + len(failed)

    def _apply_event(self, pg: Connection, entity: str, event_key: str) -> str | None:
        if entity == TREATED_PAIR_ENTITY:
            doctor_id, patient_id = map(int, event_key.split(":"))
            return self._sync_treated_pairs(pg, {(doctor_id, patient_id)})

        if entity in REPAIR_ENTITIES:
            return self._apply_repair(pg, entity, event_key)

        id_type, source_query = SOURCE_QUERIES[entity]
        kind, label, key = PROJECTION[entity]
        source_id = id_type(event_key)
        row = pg.execute(source_query, {"source_id": source_id}).mappings().one_or_none()
        if entity == "diagnosis":
            pair = (row["doctor_id"], row["patient_id"]) if row is not None else None
            return self._sync_treated(pg, source_id, pair)
        if kind == "rel":
            return self._sync_relationship_row(entity, source_id, dict(row) if row is not None else None)
        if row is not None:
            return self._upsert_node(label, key, dict(row))
        self._projection.delete_node(label, key, source_id)
        return None

    def _apply_repair(self, pg: Connection, repair: str, payload: str) -> str | None:
        entity, key_value = loads(payload)
        if repair == REPAIR_EDGE_SHAPE:
            self._projection.delete_invalid_edge_shape(entity, key_value, DERIVED_EDGE_SHAPES[entity])
            return None

        kind, label, key = PROJECTION[entity]
        if repair == REPAIR_INVALID_KEY:
            self._projection.delete_invalid_key_item(kind, label, key, projection_key_type(entity), key_value)
            return None
        if kind != "node":
            raise ValueError("Duplicate-node repair requires a node label")
        id_type, _ = SOURCE_QUERIES[entity]
        self._projection.consolidate_duplicate_nodes(label, key, id_type(key_value))
        return self._apply_event(pg, entity, key_value)

    def _sync_treated(
        self, pg: Connection, diagnosis_id: int, pair: tuple[int, int] | None,
    ) -> str | None:
        pairs = self._projection.treated_pairs(diagnosis_id)
        if pair is not None:
            pairs.add(pair)
        return self._sync_treated_pairs(pg, pairs)

    def _sync_treated_pairs(self, pg: Connection, pairs: set[tuple[int, int]]) -> str | None:
        missing = False
        for doctor_id, patient_id in sorted(pairs):
            summary = pg.execute(text("""
                SELECT min(diagnosed_at) AS first_at, max(diagnosed_at) AS last_at, count(*) AS count,
                       COALESCE(array_agg(diagnosis_id ORDER BY diagnosis_id), '{}') AS diagnosis_ids
                FROM diagnosis WHERE doctor_id = :doctor_id AND patient_id = :patient_id
            """), {"doctor_id": doctor_id, "patient_id": patient_id}).mappings().one()
            if not self._projection.recompute_treated(doctor_id, patient_id, dict(summary)):
                missing = True
        return "Missing Neo4j endpoint for TREATED" if missing else None


def main() -> None:
    settings = get_settings()
    engine, driver = create_db_engine(settings), create_graph_driver(settings)
    worker = OutboxSyncWorker(engine, driver, settings)

    def _handle_signal(signum: int, frame: FrameType | None) -> None:
        worker.stop()

    signal.signal(signal.SIGTERM, _handle_signal)
    try:
        log.info("outbox sync worker started (poll every %.1fs)", settings.outbox_poll_seconds)
        worker.run_forever()
    except NotImplementedError:
        log.warning("outbox sync worker is not implemented yet (GFR-004); exiting")
    finally:
        driver.close()
        engine.dispose()
