"""Neo4j read queries for reconciliation (GFR-006): id sets and duplicates per label or relationship type."""

from neo4j import Driver

from app.core.graph import read_session


class ReconciliationGraphRepository:
    def __init__(self, driver: Driver, database: str) -> None:
        self._driver = driver
        self._database = database

    def _values(self, cypher: str) -> list[str]:
        with read_session(self._driver, self._database) as session:
            return [str(record["k"]) for record in session.run(cypher) if record["k"] is not None]

    # Label, type and key names come from the projection map in code, never from a request.
    def ids_for_label(self, label: str, key: str) -> list[str]:
        return self._values(f"MATCH (n:`{label}`) RETURN n.`{key}` AS k")

    def ids_for_relationship(self, rel_type: str, key: str) -> list[str]:
        return self._values(f"MATCH ()-[r:`{rel_type}`]->() RETURN r.`{key}` AS k")

    def duplicate_ids(self, label: str, key: str) -> list[str]:
        """Should be empty: uniqueness constraints exist per label (GFR-003)."""
        return self._values(f"MATCH (n:`{label}`) WITH n.`{key}` AS k, count(*) AS c WHERE c > 1 RETURN k")

    def duplicate_relationship_ids(self, rel_type: str, key: str) -> list[str]:
        return self._values(f"MATCH ()-[r:`{rel_type}`]->() WITH r.`{key}` AS k, count(*) AS c WHERE c > 1 RETURN k")
