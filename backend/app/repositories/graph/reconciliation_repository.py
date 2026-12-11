"""Neo4j read queries for reconciliation (GFR-006): id sets and duplicates per label."""

from neo4j import Driver


class ReconciliationGraphRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    def ids_for_label(self, label: str, key: str) -> list[str]:
        raise NotImplementedError

    def duplicate_ids(self, label: str, key: str) -> list[str]:
        """Should be empty: uniqueness constraints exist per label (GFR-003)."""
        raise NotImplementedError
