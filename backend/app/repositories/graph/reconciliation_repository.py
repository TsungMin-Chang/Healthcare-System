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

    def link_ids(
        self, rel_type: str, owner: tuple[str, str], target: tuple[str, str], *, incoming: bool = False,
    ) -> list[str]:
        owner_label, owner_key = owner
        target_label, target_key = target
        edge = f"<-[:`{rel_type}`]-" if incoming else f"-[:`{rel_type}`]->"
        return self._values(f"""
            MATCH (owner:`{owner_label}`){edge}(target:`{target_label}`)
            RETURN toString(owner.`{owner_key}`) + ':' + toString(target.`{target_key}`) AS k
        """)

    def treated_pair_ids(self) -> list[str]:
        return self._values("""
            MATCH (d:Doctor)-[:TREATED]->(p:Patient)
            RETURN toString(d.doctor_id) + ':' + toString(p.patient_id) AS k
        """)
