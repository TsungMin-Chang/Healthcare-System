"""Graph exploration and synchronization status (GFR-004, GFR-005, GFR-006, GFR-012)."""

from neo4j import Driver
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.schemas.graph import (
    GraphNeighborhood,
    NeighborhoodQuery,
    ReconciliationCreate,
    ReconciliationReport,
    SyncStatusSummary,
)


class GraphService:
    def __init__(self, session: Session, graph: Driver, settings: Settings) -> None:
        self._session = session
        self._graph = graph
        self._settings = settings

    def neighborhood(self, query: NeighborhoodQuery) -> GraphNeighborhood:
        """GFR-012: bounded traversal; `graph_may_be_stale` if outbox rows are pending/failed for these ids."""
        raise NotImplementedError

    def sync_status(self) -> SyncStatusSummary:
        """GFR-004: counts per outbox status and the age of the oldest pending event."""
        raise NotImplementedError

    def reconcile(self, body: ReconciliationCreate) -> ReconciliationReport:
        """GFR-006: compare PostgreSQL ids with graph ids per label; optionally re-queue outbox events."""
        raise NotImplementedError
