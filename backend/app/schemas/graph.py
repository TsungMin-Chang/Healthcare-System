"""Graph exploration (GFR-012) and PostgreSQL -> Neo4j synchronization (GFR-004..006)."""

from typing import Any

from pydantic import AwareDatetime, Field

from app.schemas.common import ApiModel, ApiRequest, Id, PageQuery, QueryModel
from app.schemas.enums import GraphEntityType, SyncOp, SyncStatus


# ---------------------------------------------------------------- exploration (GFR-012)
class GraphSelection(QueryModel):
    entity_type: GraphEntityType
    entity_id: Id
    depth: int = Field(default=2, ge=1, le=2, description="Hops from the starting node (max 2).")
    max_nodes: int = Field(default=50, ge=1, le=50)
    relationship_types: list[str] | None = Field(default=None, examples=[["SERVED_BY", "WITH", "FOR"]])
    starts_from: AwareDatetime | None = Field(default=None, description="Keep time-bound nodes/edges after this.")
    starts_before: AwareDatetime | None = None


class GraphQueryRequest(GraphSelection, ApiRequest):
    pass


class GraphNode(ApiModel):
    id: str = Field(description="`<Label>:<source id>`, e.g. `Patient:42`.", examples=["Patient:42"])
    label: str
    source_id: int | str = Field(description="The PostgreSQL primary key (GFR-003).")
    display_name: str | None = Field(default=None, description="Name when the current caller may see it.")
    properties: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(ApiModel):
    id: str
    type: str
    source: str
    target: str
    properties: dict[str, Any] = Field(default_factory=dict)


class GraphNeighborhood(ApiModel):
    center: GraphNode
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    depth: int
    truncated: bool = Field(description="True when max_nodes cut the result.")
    graph_may_be_stale: bool = False


class GraphPath(ApiModel):
    node_ids: list[str] = Field(description="Nodes in traversal order, starting with the center.")
    edge_ids: list[str] = Field(description="Edges in traversal order.")


class GraphQueryRead(GraphNeighborhood):
    paths: list[GraphPath] = Field(default_factory=list)


# ---------------------------------------------------------------- sync status (GFR-004, GFR-005)
class SyncStatusSummary(ApiModel):
    pending: int
    done: int
    failed: int
    oldest_pending_at: AwareDatetime | None = None
    last_processed_at: AwareDatetime | None = None
    lag_seconds: float | None = Field(default=None, description="Age of the oldest pending event.")


class SyncEventRead(ApiModel):
    event_id: int
    entity: str
    entity_id: str
    op: SyncOp
    status: SyncStatus
    attempts: int
    last_error: str | None = None
    created_at: AwareDatetime
    processed_at: AwareDatetime | None = None


class SyncEventFilter(PageQuery):
    status: SyncStatus | None = None
    entity: str | None = None


# ---------------------------------------------------------------- reconciliation (GFR-006)
class ReconciliationCreate(ApiRequest):
    labels: list[str] | None = Field(default=None, description="Graph labels or relationship types to check. Default: all.")
    requeue: bool = Field(default=False, description="Queue outbox events to repair the differences found.")


class LabelDifference(ApiModel):
    label: str
    postgres_count: int
    graph_count: int
    missing_in_graph: list[str]
    orphaned_in_graph: list[str]
    duplicated_in_graph: list[str]
    invalid_keys_in_graph: list[str] = Field(default_factory=list, description="Neo4j IDs with a missing or invalid source key.")


class RelationshipDifference(ApiModel):
    type: str
    missing_in_graph: int
    orphaned_in_graph: int
    duplicated_in_graph: list[str] = Field(default_factory=list)
    invalid_keys_in_graph: list[str] = Field(default_factory=list)
    wrong_endpoints_in_graph: list[str] = Field(default_factory=list)
    outdated_source_ids_in_graph: list[str] = Field(default_factory=list, description="TREATED pairs with outdated diagnosis IDs.")


class ReconciliationReport(ApiModel):
    started_at: AwareDatetime
    finished_at: AwareDatetime
    labels: list[LabelDifference]
    relationships: list[RelationshipDifference]
    requeued_events: int
