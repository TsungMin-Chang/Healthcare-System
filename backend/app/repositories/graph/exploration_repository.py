"""Neo4j read queries for graph exploration (GFR-012).

`MATCH p = (n:<Label> {<key>: $id})-[r*1..2]-(m) WHERE ... RETURN p LIMIT $max_nodes`,
filtered by relationship type and date. Returns record IDs only, never clinical content.
"""

from datetime import datetime
from typing import Any

from neo4j import Driver

# GraphEntityType -> (label, key property = PostgreSQL primary key)
START_NODES: dict[str, tuple[str, str]] = {
    "patient": ("Patient", "patient_id"),
    "appointment": ("Appointment", "appointment_id"),
    "patrol_car": ("PatrolCar", "patrol_car_id"),
}


class ExplorationGraphRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    def neighborhood(
        self, entity_type: str, entity_id: int, depth: int, max_nodes: int,
        relationship_types: list[str] | None, starts_from: datetime | None, starts_before: datetime | None,
    ) -> dict[str, Any]:
        raise NotImplementedError
