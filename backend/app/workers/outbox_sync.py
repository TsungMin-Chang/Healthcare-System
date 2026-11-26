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
from types import FrameType

from neo4j import Driver
from sqlalchemy import Engine

from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.graph import create_graph_driver

log = logging.getLogger(__name__)

# outbox `entity` (= PostgreSQL table with a sync trigger) -> how it appears in Neo4j.
# ("node", label, key) or ("rel", relationship type, key). Keep in sync with design/model.py.
PROJECTION: dict[str, tuple[str, str, str]] = {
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
    "patient_location": ("rel", "LIVES_AT", "patient_location_id"),
    "patrol_schedule": ("rel", "COVERS", "patrol_schedule_id"),
    "car_crew_assignment": ("rel", "STAFFED_BY", "assignment_id"),
    "car_equipment": ("rel", "CARRIES", "car_equipment_id"),
    "dispatch": ("rel", "DISPATCHED", "dispatch_id"),
    "route_stop": ("rel", "STOP", "route_stop_id"),
    "diagnosis": ("rel", "TREATED", "diagnosis_id"),  # aggregated per (doctor, patient)
}


class OutboxSyncWorker:
    def __init__(self, engine: Engine, driver: Driver, settings: Settings) -> None:
        self._engine = engine
        self._driver = driver
        self._settings = settings
        self._stopping = False

    def stop(self, *_: object) -> None:
        self._stopping = True

    def run_forever(self) -> None:
        while not self._stopping:
            processed = self.process_batch()
            if processed == 0:
                time.sleep(self._settings.outbox_poll_seconds)

    def process_batch(self) -> int:
        """Claim up to `outbox_batch_size` pending events, apply each, mark done/failed. Returns the count."""
        raise NotImplementedError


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
