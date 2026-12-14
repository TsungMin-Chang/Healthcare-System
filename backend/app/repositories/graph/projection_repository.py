"""Neo4j WRITE side: applies PostgreSQL rows to the graph (GFR-001, GFR-002, GFR-003).

Used only by the outbox sync worker (`app.workers.outbox_sync`); API code must never
import this module. Every write is an idempotent MERGE keyed on the PostgreSQL primary
key, so replaying an outbox event is harmless. The node/relationship catalogue is in
`design/graph_schema.cypher` and `design/database_design.md` section 2.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from neo4j import Driver, ManagedTransaction, RoutingControl


@dataclass(frozen=True)
class NodeLink:
    relationship_type: str
    target_label: str
    target_key: str
    target_id: int | str | None
    incoming: bool = False


class ProjectionGraphRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    @staticmethod
    def _node_pattern(label: str, key: str, variable: str = "n", parameter: str = "source_id") -> str:
        if not label.isidentifier() or not key.isidentifier():
            raise ValueError("Invalid graph label or key property")
        return f"({variable}:{label} {{{key}: ${parameter}}})"

    @staticmethod
    def _property_assignments(variable: str, properties: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Send ISO text over Bolt and reconstruct native temporal types in Cypher."""
        values, temporal = {}, {}
        assignments = [f"{variable} += $properties"]
        for name, value in properties.items():
            if isinstance(value, datetime):
                constructor = "datetime" if value.utcoffset() is not None else "localdatetime"
            elif isinstance(value, time):
                constructor = "time" if value.utcoffset() is not None else "localtime"
            elif isinstance(value, date):
                constructor = "date"
            else:
                values[name] = value
                continue

            if not name.isidentifier():
                raise ValueError("Invalid graph temporal property")
            temporal[name] = value.isoformat()
            assignments.append(f"{variable}.{name} = {constructor}($temporal.{name})")

        return ", ".join(assignments), {"properties": values, "temporal": temporal}

    def upsert_node(
        self, label: str, key: str, properties: dict[str, Any], links: list[NodeLink] | None = None
    ) -> list[str]:
        """Upsert the node and its foreign-key links, returning missing relationship types."""
        source = self._node_pattern(label, key)
        source_id = properties[key]
        assignments, parameters = self._property_assignments("n", properties)

        def write(tx: ManagedTransaction) -> list[str]:
            tx.run(f"MERGE {source} SET {assignments}", source_id=source_id, **parameters).consume()
            missing = []
            for link in links or ():
                if not self._replace_node_link(tx, source, source_id, link):
                    missing.append(link.relationship_type)
            return missing

        with self._driver.session(database=self._database) as session:
            return session.execute_write(write)

    def _replace_node_link(
        self, tx: ManagedTransaction, source: str, source_id: int | str, link: NodeLink
    ) -> bool:
        rel_type = link.relationship_type
        if not rel_type.isidentifier():
            raise ValueError("Invalid graph relationship type")

        target = self._node_pattern(link.target_label, link.target_key, "target", "target_id")
        if link.incoming:
            old_link = f"(n)<-[old:`{rel_type}`]-(previous)"
            existing_link = f"(target)-[existing:`{rel_type}`]->(n)"
            new_link = f"(target)-[:`{rel_type}`]->(n)"
        else:
            old_link = f"(n)-[old:`{rel_type}`]->(previous)"
            existing_link = f"(n)-[existing:`{rel_type}`]->(target)"
            new_link = f"(n)-[:`{rel_type}`]->(target)"
        record = tx.run(
            f"""
            MATCH {source}
            OPTIONAL MATCH {old_link}
            WHERE NOT coalesce(previous:{link.target_label} AND previous.{link.target_key} = $target_id, false)
            DELETE old
            WITH DISTINCT n
            MATCH {target}
            OPTIONAL MATCH {existing_link}
            WITH n, target, collect(existing) AS matches
            FOREACH (duplicate IN tail(matches) | DELETE duplicate)
            MERGE {new_link}
            RETURN count(target) AS linked
            """,
            source_id=source_id,
            target_id=link.target_id,
        ).single(strict=True)
        return link.target_id is None or record["linked"] == 1

    def upsert_relationship_row(
        self, rel_type: str, row_key: str, row: dict[str, Any], *,
        source: tuple[str, str], target: tuple[str, str],
    ) -> bool:
        """Move or update a relationship by its PostgreSQL row ID."""
        if not rel_type.isidentifier() or not row_key.isidentifier():
            raise ValueError("Invalid graph relationship type or key property")
        source_label, source_key = source
        target_label, target_key = target
        source_node = self._node_pattern(source_label, source_key, "source", "source_id")
        target_node = self._node_pattern(target_label, target_key, "target", "target_id")
        properties = {name: value for name, value in row.items() if name not in (source_key, target_key)}
        assignments, parameters = self._property_assignments("edge", properties)
        records, _, _ = self._driver.execute_query(
            f"""
            OPTIONAL MATCH (previous_source)-[old:`{rel_type}` {{{row_key}: $relationship_id}}]->(previous_target)
            WHERE NOT coalesce(previous_source:{source_label} AND previous_source.{source_key} = $source_id
                               AND previous_target:{target_label} AND previous_target.{target_key} = $target_id, false)
            DELETE old
            WITH DISTINCT $relationship_id AS relationship_id
            MATCH {source_node}
            MATCH {target_node}
            OPTIONAL MATCH (source)-[existing:`{rel_type}` {{{row_key}: relationship_id}}]->(target)
            WITH source, target, relationship_id, collect(existing) AS matches
            FOREACH (duplicate IN tail(matches) | DELETE duplicate)
            MERGE (source)-[edge:`{rel_type}` {{{row_key}: relationship_id}}]->(target)
            SET {assignments}
            RETURN count(edge) AS linked
            """,
            parameters_={
                "relationship_id": row[row_key],
                "source_id": row[source_key],
                "target_id": row[target_key],
                **parameters,
            },
            database_=self._database,
        )
        return records[0]["linked"] == 1

    def delete_relationship_row(self, rel_type: str, row_key: str, source_id: int) -> None:
        if not rel_type.isidentifier() or not row_key.isidentifier():
            raise ValueError("Invalid graph relationship type or key property")
        self._driver.execute_query(
            f"MATCH ()-[edge:`{rel_type}` {{{row_key}: $source_id}}]->() DELETE edge",
            parameters_={"source_id": source_id},
            database_=self._database,
        )

    def replace_spatial_edges(self, label: str, key: str, source_id: int, endpoint_ids: list[int]) -> int:
        """Replace PostGIS-derived AFFECTS edges from either changed endpoint."""
        if label == "Route":
            other_label, other_key = "TrafficEvent", "traffic_event_id"
            old_pattern = "(n)<-[old:AFFECTS]-(previous:TrafficEvent)"
            existing_pattern = "(n)<-[existing:AFFECTS]-(other)"
            edge_pattern = "(n)<-[:AFFECTS]-(other)"
        elif label == "TrafficEvent":
            other_label, other_key = "Route", "route_id"
            old_pattern = "(n)-[old:AFFECTS]->(previous:Route)"
            existing_pattern = "(n)-[existing:AFFECTS]->(other)"
            edge_pattern = "(n)-[:AFFECTS]->(other)"
        else:
            raise ValueError(f"Unsupported AFFECTS endpoint: {label}")

        records, _, _ = self._driver.execute_query(
            f"""
            MATCH {self._node_pattern(label, key)}
            OPTIONAL MATCH {old_pattern}
            WHERE NOT previous.{other_key} IN $endpoint_ids
            DELETE old
            WITH DISTINCT n
            UNWIND $endpoint_ids AS other_id
            MATCH (other:{other_label} {{{other_key}: other_id}})
            OPTIONAL MATCH {existing_pattern}
            WITH n, other, collect(existing) AS matches
            FOREACH (duplicate IN tail(matches) | DELETE duplicate)
            MERGE {edge_pattern}
            RETURN count(other) AS linked
            """,
            parameters_={"source_id": source_id, "endpoint_ids": endpoint_ids},
            database_=self._database,
        )
        return records[0]["linked"]

    def upsert_spatial_node(
        self, label: str, key: str, properties: dict[str, Any], covered_ids: list[int]
    ) -> int:
        """Upsert an Area or Location and return the number of matched IN_AREA endpoints."""
        if label == "Area":
            other_label, other_key = "Location", "location_id"
            old_membership = "(n)<-[edge:IN_AREA]-(previous)"
            existing_membership = "(other)-[existing:IN_AREA]->(n)"
            new_membership = "(other)-[:IN_AREA]->(n)"
        elif label == "Location":
            other_label, other_key = "Area", "area_id"
            old_membership = "(n)-[edge:IN_AREA]->(previous)"
            existing_membership = "(n)-[existing:IN_AREA]->(other)"
            new_membership = "(n)-[:IN_AREA]->(other)"
        else:
            raise ValueError(f"Unsupported spatial node: {label}")

        records, _, _ = self._driver.execute_query(
            f"""
            MERGE {self._node_pattern(label, key)}
            SET n += $properties
            WITH n
            OPTIONAL MATCH {old_membership}
            WHERE NOT previous.{other_key} IN $covered_ids
            DELETE edge
            WITH DISTINCT n
            UNWIND $covered_ids AS other_id
            MATCH (other:{other_label} {{{other_key}: other_id}})
            OPTIONAL MATCH {existing_membership}
            WITH n, other, collect(existing) AS matches
            FOREACH (duplicate IN tail(matches) | DELETE duplicate)
            MERGE {new_membership}
            RETURN count(other) AS linked
            """,
            parameters_={
                "source_id": properties[key],
                "properties": properties,
                "covered_ids": covered_ids,
            },
            database_=self._database,
        )
        return records[0]["linked"]

    def delete_node(self, label: str, key: str, source_id: Any) -> None:
        """Delete the node and its relationships if the source row is gone."""
        self._driver.execute_query(
            f"MATCH {self._node_pattern(label, key)} DETACH DELETE n",
            parameters_={"source_id": source_id},
            database_=self._database,
        )

    def delete_invalid_key_item(
        self, kind: str, label: str, key: str, key_type: str, element_id: str,
    ) -> None:
        if not label.isidentifier() or not key.isidentifier():
            raise ValueError("Invalid projection label or key")
        if kind == "node":
            pattern, removal = f"(item:{label})", "DETACH DELETE"
        else:
            pattern, removal = f"()-[item:`{label}`]->()", "DELETE"
        self._driver.execute_query(f"""
            MATCH {pattern}
            WHERE elementId(item) = $id AND (item.{key} IS NULL OR NOT (item.{key} IS :: {key_type}))
            {removal} item
        """, id=element_id, database_=self._database)

    def delete_invalid_edge_shape(self, relationship: str, element_id: str, allowed: list[list[str]]) -> None:
        if not relationship.isidentifier():
            raise ValueError("Invalid graph relationship type")
        self._driver.execute_query(f"""
            MATCH (s)-[r:`{relationship}`]->(t)
            WHERE elementId(r) = $id
              AND NOT any(pair IN $allowed WHERE pair[0] IN labels(s) AND pair[1] IN labels(t))
            DELETE r
        """, id=element_id, allowed=allowed, database_=self._database)

    def consolidate_duplicate_nodes(self, label: str, key: str, source_id: int | str) -> None:
        """Keep one node for a source key and move links atomically before refreshing its projection."""
        pattern = self._node_pattern(label, key)

        def write(tx: ManagedTransaction) -> None:
            id_rows = tx.run(f"""
                MATCH {pattern}
                RETURN elementId(n) AS id ORDER BY id
            """, source_id=source_id)
            ids = [row["id"] for row in id_rows]
            if len(ids) < 2:
                return
            survivor, *duplicates = ids
            rows = tx.run("""
                MATCH (s)-[r]->(t)
                WHERE elementId(s) IN $duplicates OR elementId(t) IN $duplicates
                RETURN CASE WHEN elementId(s) IN $duplicates THEN $survivor ELSE elementId(s) END AS source,
                       CASE WHEN elementId(t) IN $duplicates THEN $survivor ELSE elementId(t) END AS target,
                       type(r) AS type, properties(r) AS properties
                ORDER BY elementId(r)
            """, duplicates=duplicates, survivor=survivor).data()
            tx.run("""
                MATCH (n) WHERE elementId(n) IN $duplicates DETACH DELETE n
            """, duplicates=duplicates).consume()
            for edge in rows:
                tx.run("""
                    MATCH (s), (t) WHERE elementId(s) = $source AND elementId(t) = $target
                    OPTIONAL MATCH (s)-[previous:$($type)]->(t)
                    WHERE properties(previous) = $properties
                    WITH s, t, count(previous) AS existing
                    WHERE existing = 0
                    CREATE (s)-[r:$($type)]->(t)
                    SET r = $properties
                """, **edge).consume()

        with self._driver.session(database=self._database) as session:
            session.execute_write(write)

    def treated_pairs(self, diagnosis_id: int) -> set[tuple[int, int]]:
        records = self._driver.execute_query("""
            MATCH (d:Doctor)-[r:TREATED]->(p:Patient)
            WHERE $id IN r.diagnosis_ids
            RETURN d.doctor_id AS doctor_id, p.patient_id AS patient_id
        """, id=diagnosis_id, database_=self._database, routing_=RoutingControl.READ).records
        return {(row["doctor_id"], row["patient_id"]) for row in records}

    def recompute_treated(self, doctor_id: int, patient_id: int, summary: dict[str, Any]) -> bool:
        params = {"doctor_id": doctor_id, "patient_id": patient_id}
        if not summary["diagnosis_ids"]:
            self._driver.execute_query("""
                MATCH (:Doctor {doctor_id: $doctor_id})-[r:TREATED]->(:Patient {patient_id: $patient_id})
                DELETE r
            """, parameters_=params, database_=self._database)
            return True

        assignments, properties = self._property_assignments("r", summary)
        records = self._driver.execute_query(f"""
            MATCH (d:Doctor {{doctor_id: $doctor_id}}), (p:Patient {{patient_id: $patient_id}})
            OPTIONAL MATCH (d)-[existing:TREATED]->(p)
            WITH d, p, collect(existing) AS matches
            FOREACH (duplicate IN tail(matches) | DELETE duplicate)
            MERGE (d)-[r:TREATED]->(p)
            SET {assignments}
            RETURN count(r) AS linked
        """, parameters_={**params, **properties}, database_=self._database).records
        return records[0]["linked"] > 0
