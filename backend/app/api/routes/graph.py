"""Graph & scheduling controller, graph part: exploration (GFR-012) and sync administration (GFR-004..006)."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, status
from neo4j import Driver

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, D, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.errors import problem_responses
from app.core.graph import get_graph_driver
from app.schemas.common import Page, PathId
from app.schemas.graph import (
    GraphNeighborhood,
    GraphQueryRead,
    GraphQueryRequest,
    GraphSelection,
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
    query: Annotated[GraphSelection, Query()], user: CurrentUser, db: DbSession,
    settings: AppSettings, graph: Annotated[Driver, Depends(get_graph_driver)],
) -> GraphNeighborhood:
    """Relationships around a patient, appointment or patrol car, up to 2 hops and 50 nodes. (GFR-012)

    Variable-length Cypher match from the node keyed by its PostgreSQL id, filtered by
    relationship type and date. Nodes carry record IDs only; opening a clinical record
    goes through RD-001 so the read is logged.
    """
    return GraphService(db, graph, settings).neighborhood(query, user)


@router.post("/queries", dependencies=[allow(A, D, C, P)], responses={**NOT_FOUND, **problem_responses(502)})
def query_graph(
    query: Annotated[GraphQueryRequest, Body(openapi_examples={"appointment": {
        "summary": "Appointment neighborhood", "value": {"entity_type": "appointment", "entity_id": 112, "depth": 2},
    }})],
    user: CurrentUser, db: DbSession, settings: AppSettings,
    graph: Annotated[Driver, Depends(get_graph_driver)],
) -> GraphQueryRead:
    """Return a scoped graph with ordered traversal paths through the Neo4j HTTP Query API. (GFR-012)

    The server owns the parameterized read query. Visibility, filters and name permissions match the
    neighborhood endpoint. Nodes without an authorized display name can be labeled by their type and ID.
    Each path lists node and edge IDs in traversal order. Edges preserve their stored direction.
    """
    return GraphService(db, graph, settings).neighborhood(query, user, use_query_api=True)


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
    """Compare the graph projection with PostgreSQL. (GFR-006)

    Send an empty object to preview missing, duplicate, orphaned or malformed items, wrong endpoints,
    and outdated TREATED memberships. Set requeue=true to queue repairs and check sync status.
    """
    return GraphService(db, graph, settings).reconcile(body)
