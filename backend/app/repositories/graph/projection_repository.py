"""Neo4j WRITE side: applies PostgreSQL rows to the graph (GFR-001, GFR-002, GFR-003).

Used only by the outbox sync worker (`app.workers.outbox_sync`); API code must never
import this module. Every write is an idempotent MERGE keyed on the PostgreSQL primary
key, so replaying an outbox event is harmless. The node/relationship catalogue is in
`design/graph_schema.cypher` and `design/database_design.md` section 2.
"""

from typing import Any

from neo4j import Driver


class ProjectionGraphRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    def upsert_node(self, label: str, key: str, properties: dict[str, Any]) -> None:
        """MERGE (n:<label> {<key>: $id}) SET n += $props, n.synced_at = datetime()."""
        raise NotImplementedError

    def delete_node(self, label: str, key: str, source_id: Any) -> None:
        """MATCH (n:<label> {<key>: $id}) DETACH DELETE n."""
        raise NotImplementedError

    def replace_relationships(
        self, from_label: str, from_key: str, from_id: Any, rel_type: str, targets: list[dict[str, Any]]
    ) -> None:
        """Rewrite the outgoing <rel_type> edges of one node (FK-derived relationships)."""
        raise NotImplementedError

    def upsert_relationship_row(self, rel_type: str, row_key: str, row: dict[str, Any]) -> None:
        """Relationships backed by their own table (COVERS, STAFFED_BY, ...) carry that row's id."""
        raise NotImplementedError

    def recompute_treated(self, doctor_id: int, patient_id: int, first_at: Any, last_at: Any, count: int) -> None:
        """(:Doctor)-[:TREATED {first_at, last_at, count}]->(:Patient): ids and dates only."""
        raise NotImplementedError
