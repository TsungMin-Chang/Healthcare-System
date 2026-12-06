"""Graph & scheduling controller, graph part: exploration (GFR-012) and sync administration (GFR-004..006)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from neo4j import Driver

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, D, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.graph import get_graph_driver
from app.schemas.common import Page, PathId
from app.schemas.graph import (
    GraphNeighborhood,
    NeighborhoodQuery,
    ReconciliationCreate,
    ReconciliationReport,
    SyncEventFilter,
    SyncEventRead,
    SyncStatusSummary,
)
from app.services.graph_service import GraphService

router = APIRouter(prefix="/graph", tags=["Graph & scheduling"], responses=PROTECTED_RESPONSES)


@router.get("/neighborhoods", dependencies=[allow(A, D, C, P)], responses=NOT_FOUND)
def get_neighborhood(
    query: Annotated[NeighborhoodQuery, Query()], user: CurrentUser, db: DbSession,
    settings: AppSettings, graph: Annotated[Driver, Depends(get_graph_driver)],
) -> GraphNeighborhood:
    """Relationships around a patient, appointment or patrol car, up to 2 hops and 50 nodes. (GFR-012)

    Variable-length Cypher match from the node keyed by its PostgreSQL id, filtered by
    relationship type and date. Nodes carry record IDs only; opening a clinical record
    goes through RD-001 so the read is logged.
    """
    return GraphService(db, graph, settings).neighborhood(query, user)


@router.get("/sync-status", dependencies=[allow(A)])
def get_sync_status(db: DbSession, settings: AppSettings) -> SyncStatusSummary:
    """Pending / done / failed counts of the PostgreSQL -> Neo4j outbox, and the current lag. (GFR-004, GFR-005)"""
    return GraphService(db, None, settings).sync_status()


@router.get("/sync-events", dependencies=[allow(A)])
def list_sync_events(
    filters: Annotated[SyncEventFilter, Query()], db: DbSession, settings: AppSettings
) -> Page[SyncEventRead]:
    """List outbox events, e.g. the failed ones with their last error. (GFR-004, GFR-005)"""
    return GraphService(db, None, settings).list_events(filters)


@router.post(
    "/sync-events/{event_id}/retries",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[allow(A)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def retry_sync_event(event_id: PathId, db: DbSession, settings: AppSettings) -> SyncEventRead:
    """Put a failed outbox event back to pending for the sync worker. (GFR-005)"""
    return GraphService(db, None, settings).retry_event(event_id)


@router.post("/reconciliations", dependencies=[allow(A)])
def run_reconciliation(
    body: ReconciliationCreate,
    db: DbSession,
    settings: AppSettings,
    graph: Annotated[Driver, Depends(get_graph_driver)],
) -> ReconciliationReport:
    """Compare PostgreSQL ids with Neo4j nodes per label; report missing, duplicate and orphaned items. (GFR-006)

    With `requeue=true`, queues outbox events that repair the differences.
    """
    return GraphService(db, graph, settings).reconcile(body)
