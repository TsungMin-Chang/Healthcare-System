"""Neo4j read queries for scheduling options (GFR-007 ... GFR-010).

Starting point: the GFR-010 sketch at the end of `design/graph_schema.cypher`.
All queries run in READ transactions (`app.core.graph.read_session`).
"""

from datetime import datetime
from typing import Any

from neo4j import Driver


class SchedulingGraphRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    def doctor_candidates(
        self, patient_id: int, window_start: datetime, window_end: datetime, specialty_code: str | None,
        preferred_doctor_id: int | None, search_days: int,
    ) -> list[dict[str, Any]]:
        """GFR-007 + GFR-009: Patient -> Area <- Doctor -> free TimeSlot, busy/unavailable excluded."""
        raise NotImplementedError

    def patrol_car_candidates(self, patient_id: int, slot_id: int, required_equipment_type: str | None) -> list[dict[str, Any]]:
        """GFR-008 + GFR-009: cars covering the area at the slot time, crewed, equipped, not busy."""
        raise NotImplementedError

    def booking_options(
        self, patient_id: int, window_start: datetime, window_end: datetime, modality: str,
        specialty_code: str | None, search_days: int, limit: int = 50,
    ) -> list[dict[str, Any]]:
        """GFR-010: all doctor/slot(/car) combinations, labelled as requested or alternative."""
        raise NotImplementedError
