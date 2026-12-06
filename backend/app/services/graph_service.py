"""Graph exploration and synchronization status (GFR-004, GFR-005, GFR-006, GFR-012)."""

import logging
from collections import Counter, defaultdict
from dataclasses import dataclass

from neo4j import Driver
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import now_in
from app.repositories.graph.exploration_repository import NODE_ENTITIES, START_NODES, ExplorationGraphRepository
from app.repositories.graph.reconciliation_repository import ReconciliationGraphRepository
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.graph_scope_repository import GraphScopeRepository
from app.repositories.postgres.outbox_repository import OutboxRepository
from app.schemas.common import Page
from app.schemas.enums import Role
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
from app.workers.outbox_sync import NODE_LINKS, PROJECTION, TREATED_PAIR_ENTITY

log = logging.getLogger(__name__)
LIST_LIMIT = 100   # at most this many ids per list in a reconciliation report


@dataclass(frozen=True)
class ProjectedLink:
    relationship: str
    owner_table: str
    target_table: str
    foreign_key: str | None
    incoming: bool = False


NODE_TABLES = {name: table for table, (kind, name, _) in PROJECTION.items() if kind == "node"}
PROJECTED_LINKS = (
    *(ProjectedLink(kind, NODE_TABLES[label], target, fk, incoming=label == "TimeSlot")
      for label, links in NODE_LINKS.items() for fk, kind, target in links),
    *(ProjectedLink("HAS_UNAVAILABILITY", "resource_unavailability", target, PROJECTION[target][2], incoming=True)
      for target in ("doctor", "patrol_car", "crew_member")),
    ProjectedLink("IN_AREA", "location", "area", None),
    ProjectedLink("AFFECTS", "traffic_event", "route", None),
)


class GraphService:
    def __init__(self, session: Session, graph: Driver, settings: Settings) -> None:
        self._session = session
        self._graph = graph
        self._settings = settings

    def neighborhood(self, query: NeighborhoodQuery, principal: Principal) -> GraphNeighborhood:
        label, _ = START_NODES[query.entity_type]
        allowed = None
        if principal.role != Role.admin:
            field = {Role.patient: "patient_id", Role.doctor: "doctor_id", Role.crew: "crew_member_id"}.get(principal.role)
            value = getattr(principal, field) if field is not None else None
            if field is None or value is None:
                raise NotFound(label, query.entity_id)
            allowed = AppointmentRepository(self._session).graph_visibility({field: value})
            if query.entity_id not in allowed[label]:
                raise NotFound(label, query.entity_id)
        if query.starts_from and query.starts_before and query.starts_before <= query.starts_from:
            raise ApiError(422, "invalid_graph_window", "starts_before must be after starts_from.")

        keys = {node_label: key for kind, node_label, key in PROJECTION.values() if kind == "node"}
        outbox = OutboxRepository(self._session)
        unresolved = outbox.unresolved_keys()
        scope = GraphScopeRepository(self._session)
        scope_args = (
            f"{NODE_ENTITIES[label]}:{query.entity_id}", query.depth, query.relationship_types,
            query.starts_from, query.starts_before,
            {NODE_ENTITIES[node_label]: ids for node_label, ids in (allowed or {}).items()},
        )
        # Check PostgreSQL too: an incoming relationship may be missing from the graph.
        current_keys = scope.neighborhood_keys(*scope_args) if unresolved else set()
        match = ExplorationGraphRepository(self._graph, self._settings.neo4j_database).neighborhood(
            query.entity_type, query.entity_id, query.depth, query.max_nodes, query.relationship_types,
            query.starts_from, query.starts_before, keys=keys, allowed=allowed,
        )
        if match is None:
            raise NotFound(label, query.entity_id)
        result, projected_keys = match
        after = outbox.unresolved_keys()
        if after:
            current_keys.update(scope.neighborhood_keys(*scope_args))
        result.graph_may_be_stale = bool((unresolved | after) & (projected_keys | current_keys))
        return result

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
        """Compare graph and PostgreSQL keys and queue idempotent repairs through the outbox."""
        started = now_in(self._settings.tz)
        outbox = OutboxRepository(self._session)
        graph = ReconciliationGraphRepository(self._graph, self._settings.neo4j_database)
        labels, relationships, requeued = [], [], 0
        try:
            # v3 has a different route-stop schema and is outside this graph catalog.
            relationships_by_type = defaultdict(list)
            repairs = defaultdict(set)
            for link in PROJECTED_LINKS:
                if body.labels and link.relationship not in body.labels:
                    continue
                _, owner_label, owner_key = PROJECTION[link.owner_table]
                _, target_label, target_key = PROJECTION[link.target_table]
                pg_keys = (outbox.spatial_link_ids(link.relationship) if link.foreign_key is None
                           else outbox.link_ids(link.owner_table, owner_key, link.foreign_key))
                counts = Counter(graph.link_ids(
                    link.relationship, (owner_label, owner_key), (target_label, target_key),
                    incoming=link.incoming,
                ))
                missing = pg_keys - counts.keys()
                orphaned = counts.keys() - pg_keys
                duplicates = {key for key, count in counts.items() if count > 1}
                relationships_by_type[link.relationship].append((missing, orphaned, duplicates))
                if body.requeue:
                    repairs[link.owner_table].update(k.split(":", 1)[0] for k in missing | orphaned | duplicates)
            for kind, differences in relationships_by_type.items():
                relationships.append(RelationshipDifference(
                    type=kind, missing_in_graph=sum(len(missing) for missing, _, _ in differences),
                    orphaned_in_graph=sum(len(orphaned) for _, orphaned, _ in differences),
                    duplicated_in_graph=sorted(key for _, _, duplicates in differences for key in duplicates)[:LIST_LIMIT],
                ))

            projection = {**PROJECTION, "trip": ("node", "Trip", "trip_id")}   # trip: v3 preview only
            for table, (kind, name, key) in projection.items():
                if body.labels and name not in body.labels:
                    continue
                if not outbox.table_exists(table):
                    continue
                entity = table
                if table == "diagnosis":
                    entity = TREATED_PAIR_ENTITY
                    pg_ids = set(outbox.treated_pair_ids())
                    graph_list = graph.treated_pair_ids()
                else:
                    pg_ids = set(outbox.ids(table, key))
                    graph_list = (graph.ids_for_label(name, key) if kind == "node"
                                  else graph.ids_for_relationship(name, key))
                counts = Counter(graph_list)
                graph_ids = set(counts)
                missing = sorted(pg_ids - graph_ids, key=_id_order)
                orphaned = sorted(graph_ids - pg_ids, key=_id_order)
                duplicated = sorted((k for k, count in counts.items() if count > 1), key=_id_order)
                if body.requeue and table != "trip":
                    # Node uniqueness is enforced by schema constraints; relationship upserts can deduplicate.
                    updates = missing + ([k for k in duplicated if k in pg_ids] if kind == "rel" else [])
                    if kind == "node":
                        repairs[entity].update(updates)
                        repairs[entity].difference_update(orphaned)
                    else:
                        requeued += outbox.enqueue(entity, updates, "upsert")
                    requeued += outbox.enqueue(entity, orphaned, "delete")
                if kind == "node":
                    labels.append(LabelDifference(
                        label=name, postgres_count=len(pg_ids), graph_count=len(graph_list),
                        missing_in_graph=missing[:LIST_LIMIT], orphaned_in_graph=orphaned[:LIST_LIMIT],
                        duplicated_in_graph=duplicated[:LIST_LIMIT],
                    ))
                else:
                    relationships.append(RelationshipDifference(
                        type=name, missing_in_graph=len(missing), orphaned_in_graph=len(orphaned),
                        duplicated_in_graph=duplicated[:LIST_LIMIT],
                    ))
            if body.requeue:
                for entity, keys in repairs.items():
                    requeued += outbox.enqueue(entity, sorted(keys, key=_id_order), "upsert")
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
