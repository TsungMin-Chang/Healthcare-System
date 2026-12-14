"""Neo4j read queries for reconciliation (GFR-006): id sets and duplicates per label or relationship type."""

from neo4j import Driver

from app.core.graph import read_session


EndpointPair = tuple[str | None, int | str | None, str | None, int | str | None]


class ReconciliationGraphRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    def counts_by_id(self, label: str, key: str, key_type: str) -> dict[str, int]:
        if not label.isidentifier() or not key.isidentifier():
            raise ValueError("Invalid projection label or key")
        with read_session(self._driver, self._database) as session:
            return {
                row["id"]: row["count"] for row in session.run(f"""
                    MATCH (item:{label})
                    WHERE item.{key} IS :: {key_type} NOT NULL
                    RETURN toString(item.{key}) AS id, count(*) AS count
                """)
            }

    def row_edges(self, relationship: str, key: str, keys: dict[str, str]) -> list[tuple[str, EndpointPair]]:
        if not relationship.isidentifier() or not key.isidentifier():
            raise ValueError("Invalid projection relationship or row key")
        with read_session(self._driver, self._database) as session:
            records = session.run(f"""
                MATCH (s)-[r:`{relationship}`]->(t)
                WHERE r.{key} IS :: INTEGER NOT NULL
                WITH s, r, t,
                     CASE WHEN size(labels(s)) = 1 THEN head(labels(s)) END AS source_label,
                     CASE WHEN size(labels(t)) = 1 THEN head(labels(t)) END AS target_label
                WITH r, source_label, s[$keys[source_label]] AS source_id,
                        target_label, t[$keys[target_label]] AS target_id
                RETURN toString(r.{key}) AS id, source_label, target_label,
                       CASE WHEN source_id IS :: INTEGER NOT NULL OR source_id IS :: STRING NOT NULL
                            THEN source_id END AS source_id,
                       CASE WHEN target_id IS :: INTEGER NOT NULL OR target_id IS :: STRING NOT NULL
                            THEN target_id END AS target_id
            """, keys=keys)
            return [
                (row["id"], (row["source_label"], row["source_id"], row["target_label"], row["target_id"]))
                for row in records
            ]

    def invalid_key_items(self, label: str, key: str, key_type: str, *, relationship: bool) -> list[str]:
        if not label.isidentifier() or not key.isidentifier():
            raise ValueError("Invalid projection label or key")
        pattern = f"()-[item:`{label}`]->()" if relationship else f"(item:{label})"
        with read_session(self._driver, self._database) as session:
            return [row["id"] for row in session.run(f"""
                MATCH {pattern}
                WHERE item.{key} IS NULL OR NOT (item.{key} IS :: {key_type})
                RETURN elementId(item) AS id
            """)]

    def invalid_edge_shapes(self, allowed: dict[str, list[list[str]]]) -> list[tuple[str, str]]:
        with read_session(self._driver, self._database) as session:
            rows = session.run("""
                MATCH (s)-[r]->(t)
                WHERE type(r) IN keys($allowed)
                  AND NOT any(pair IN $allowed[type(r)] WHERE pair[0] IN labels(s) AND pair[1] IN labels(t))
                RETURN type(r) AS type, elementId(r) AS id
            """, allowed=allowed)
            return [(row["type"], row["id"]) for row in rows]

    def treated_source_ids(self) -> dict[tuple[int, int], list[list[int]]]:
        with read_session(self._driver, self._database) as session:
            return {
                (row["doctor_id"], row["patient_id"]): row["diagnosis_ids"] for row in session.run("""
                    MATCH (d:Doctor)-[r:TREATED]->(p:Patient)
                    WHERE d.doctor_id IS :: INTEGER NOT NULL AND p.patient_id IS :: INTEGER NOT NULL
                    RETURN d.doctor_id AS doctor_id, p.patient_id AS patient_id,
                           collect(CASE WHEN r.diagnosis_ids IS :: LIST<INTEGER NOT NULL> NOT NULL
                                        THEN r.diagnosis_ids ELSE [] END) AS diagnosis_ids
                """)
            }

    def edge_counts(
        self, relationship: str, source: tuple[str, str], target: tuple[str, str],
        *, source_type: str, target_type: str,
    ) -> dict[tuple[int | str, int | str], int]:
        source_label, source_key = source
        target_label, target_key = target
        if not all(name.isidentifier() for name in (relationship, *source, *target)):
            raise ValueError("Invalid projection relationship or endpoint")
        with read_session(self._driver, self._database) as session:
            return {
                (row["source"], row["target"]): row["count"]
                for row in session.run(f"""
                    MATCH (s:{source_label})-[r:`{relationship}`]->(t:{target_label})
                    WHERE s.{source_key} IS :: {source_type} NOT NULL AND t.{target_key} IS :: {target_type} NOT NULL
                    RETURN s.{source_key} AS source, t.{target_key} AS target, count(*) AS count
                """)
            }
