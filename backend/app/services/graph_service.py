"""Graph exploration and synchronization status (GFR-004, GFR-005, GFR-006, GFR-012)."""

import logging

from neo4j import Driver
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError, Conflict, NotFound
from app.core.timeutils import now_in
from app.repositories.graph.reconciliation_repository import ReconciliationGraphRepository
from app.repositories.postgres.outbox_repository import OutboxRepository
from app.schemas.common import Page
from app.schemas.graph import (
    GraphNeighborhood,
    LabelDifference,
    NeighborhoodQuery,
    ReconciliationCreate,
    ReconciliationReport,
    RelationshipDifference,
    SyncEventFilter,
    SyncEventRead,
    SyncStatusSummary,
)
from app.services.paging import to_page
from app.workers.outbox_sync import PROJECTION

log = logging.getLogger(__name__)
LIST_LIMIT = 100   # at most this many ids per list in a reconciliation report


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
        outbox = OutboxRepository(self._session)
        counts, times = outbox.status_counts(), outbox.times()
        return SyncStatusSummary(
            pending=counts.get("pending", 0), done=counts.get("done", 0), failed=counts.get("failed", 0),
            oldest_pending_at=times.oldest_pending_at, last_processed_at=times.last_processed_at,
            lag_seconds=round(times.lag_seconds, 1) if times.lag_seconds is not None else None,
        )

    def list_events(self, filters: SyncEventFilter) -> Page[SyncEventRead]:
        """GFR-004/005: outbox events, newest first, e.g. the failed ones with their error."""
        rows, total = OutboxRepository(self._session).search(
            filters.status.value if filters.status else None, filters.entity, filters.limit, filters.offset
        )
        return to_page(rows, total, filters, SyncEventRead)

    def retry_event(self, event_id: int) -> SyncEventRead:
        """GFR-005: put a failed event back to pending for the worker."""
        outbox = OutboxRepository(self._session)
        current = outbox.get(event_id)
        if current is None:
            raise NotFound("Sync event", event_id)
        row = outbox.retry(event_id)
        if row is None:
            raise Conflict("not_failed", f"Sync event {event_id} is {current.status}; only failed events can be retried.")
        self._session.commit()
        return SyncEventRead.model_validate(row)

    def reconcile(self, body: ReconciliationCreate) -> ReconciliationReport:
        """GFR-006: compare PostgreSQL ids with graph ids per label and relationship type; with
        `requeue`, queue upsert events for what the graph misses and delete events for orphans.
        TREATED is left out: it is one edge per doctor and patient, recomputed from `diagnosis`."""
        started = now_in(self._settings.tz)
        outbox = OutboxRepository(self._session)
        graph = ReconciliationGraphRepository(self._graph, self._settings.neo4j_database)
        labels, relationships, requeued = [], [], 0
        try:
            projection = {**PROJECTION, "trip": ("node", "Trip", "trip_id")}   # trip: v3 only
            for table, (kind, name, key) in projection.items():
                if table == "diagnosis" or (body.labels and name not in body.labels):
                    continue
                if not outbox.table_exists(table):
                    continue
                pg_ids = set(outbox.ids(table, key))
                if kind == "node":
                    graph_list = graph.ids_for_label(name, key)
                    duplicated = graph.duplicate_ids(name, key)
                else:
                    graph_list = graph.ids_for_relationship(name, key)
                    duplicated = graph.duplicate_relationship_ids(name, key)
                graph_ids = set(graph_list)
                missing = sorted(pg_ids - graph_ids, key=_id_order)
                orphaned = sorted(graph_ids - pg_ids, key=_id_order)
                if body.requeue:
                    requeued += outbox.enqueue(table, missing, "upsert") + outbox.enqueue(table, orphaned, "delete")
                if kind == "node":
                    labels.append(LabelDifference(
                        label=name, postgres_count=len(pg_ids), graph_count=len(graph_list),
                        missing_in_graph=missing[:LIST_LIMIT], orphaned_in_graph=orphaned[:LIST_LIMIT],
                        duplicated_in_graph=duplicated[:LIST_LIMIT],
                    ))
                else:
                    relationships.append(RelationshipDifference(
                        type=name, missing_in_graph=len(missing), orphaned_in_graph=len(orphaned)
                    ))
        except ApiError:
            raise
        except Exception as exc:   # Neo4j down or not set up yet
            log.warning("reconciliation failed: %s", exc)
            self._session.rollback()
            raise ApiError(503, "graph_unavailable", f"Neo4j could not be read: {type(exc).__name__}.") from exc
        if body.requeue:
            self._session.commit()
        return ReconciliationReport(
            started_at=started, finished_at=now_in(self._settings.tz),
            labels=labels, relationships=relationships, requeued_events=requeued,
        )


def _id_order(value: str):
    """Sort numeric ids as numbers, others as text."""
    return (0, int(value), "") if value.isdigit() else (1, 0, value)
