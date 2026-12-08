"""Graph exploration and synchronization status (GFR-004, GFR-005, GFR-006, GFR-012)."""

import logging
from collections import Counter, defaultdict
from dataclasses import dataclass
from json import dumps

from neo4j import Driver
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import now_in
from app.repositories.graph.exploration_repository import NODE_ENTITIES, START_NODES, ExplorationGraphRepository
from app.repositories.graph.reconciliation_repository import ReconciliationGraphRepository
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.doctor_repository import DoctorRepository
from app.repositories.postgres.graph_scope_repository import GraphScopeRepository
from app.repositories.postgres.outbox_repository import OutboxRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.schemas.common import Page
from app.schemas.enums import Role
from app.schemas.graph import (
    GraphQueryRead,
    GraphSelection,
    LabelDifference,
    ReconciliationCreate,
    ReconciliationReport,
    RelationshipDifference,
    SyncEventFilter,
    SyncEventRead,
    SyncStatusSummary,
)
from app.services.paging import to_page
from app.workers.outbox_sync import (
    DERIVED_EDGE_SHAPES,
    NODE_LINKS,
    PROJECTION,
    RELATIONSHIP_ENDPOINTS,
    REPAIR_DUPLICATE_NODE,
    REPAIR_EDGE_SHAPE,
    REPAIR_INVALID_KEY,
    TREATED_PAIR_ENTITY,
    link_is_incoming,
    projection_key_type,
)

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
    *(ProjectedLink(kind, NODE_TABLES[label], target, fk, incoming=link_is_incoming(kind))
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

    def neighborhood(self, query: GraphSelection, principal: Principal, *, use_query_api: bool = False) -> GraphQueryRead:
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
        match = ExplorationGraphRepository(self._graph, self._settings).neighborhood(
            query.entity_type, query.entity_id, query.depth, query.max_nodes, query.relationship_types,
            query.starts_from, query.starts_before, keys=keys, allowed=allowed, use_query_api=use_query_api,
        )
        if match is None:
            raise NotFound(label, query.entity_id)
        result, projected_keys = match
        after = outbox.unresolved_keys()
        if after:
            current_keys.update(scope.neighborhood_keys(*scope_args))
        result.graph_may_be_stale = bool((unresolved | after) & (projected_keys | current_keys))
        self._add_display_names(result, principal, allowed)
        return result

    def _add_display_names(
        self, result: GraphQueryRead, principal: Principal, allowed: dict[str, list[int]] | None,
    ) -> None:
        if principal.role not in (Role.admin, Role.doctor, Role.patient):
            return
        nodes = [result.center, *result.nodes]
        patients = {node.source_id for node in nodes if node.label == "Patient" and isinstance(node.source_id, int)}
        doctors = {node.source_id for node in nodes if node.label == "Doctor" and isinstance(node.source_id, int)}
        if allowed is not None:
            patients.intersection_update(allowed["Patient"])
        if principal.role == Role.patient:
            patients.intersection_update({principal.patient_id})
        if principal.role == Role.doctor:
            doctors.intersection_update({principal.doctor_id})
        patient_names = PatientRepository(self._session).display_names(patients)
        doctor_names = DoctorRepository(self._session).display_names(
            doctors, patient_id=principal.patient_id if principal.role == Role.patient else None,
        )
        names = {"Patient": patient_names, "Doctor": doctor_names}
        for node in nodes:
            node.display_name = names.get(node.label, {}).get(node.source_id)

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
                endpoints = ((owner_label, owner_key), (target_label, target_key))
                types = (projection_key_type(link.owner_table), projection_key_type(link.target_table))
                if link.incoming:
                    endpoints, types = endpoints[::-1], types[::-1]
                graph_counts = graph.edge_counts(link.relationship, *endpoints, source_type=types[0], target_type=types[1])
                counts = {f"{b}:{a}" if link.incoming else f"{a}:{b}": count for (a, b), count in graph_counts.items()}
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

            shapes = {kind: shapes for kind, shapes in DERIVED_EDGE_SHAPES.items()
                      if not body.labels or kind in body.labels}
            shape_errors: dict[str, list[str]] = defaultdict(list)
            for kind, element_id in graph.invalid_edge_shapes(shapes):
                shape_errors[kind].append(element_id)
            if body.requeue:
                for kind, ids in shape_errors.items():
                    requeued += outbox.enqueue(REPAIR_EDGE_SHAPE, [dumps([kind, id_]) for id_ in ids], "delete")
            for difference in relationships:
                difference.wrong_endpoints_in_graph = sorted(shape_errors[difference.type])[:LIST_LIMIT]

            projection = {**PROJECTION, "trip": ("node", "Trip", "trip_id")}   # trip: v3 preview only
            node_keys = {label: key for kind, label, key in projection.values() if kind == "node"}
            for table, (kind, name, key) in projection.items():
                if body.labels and name not in body.labels:
                    continue
                if not outbox.table_exists(table):
                    continue
                entity = table
                invalid: list[str] = []
                wrong = set()
                outdated = set()
                if table == "diagnosis":
                    entity = TREATED_PAIR_ENTITY
                    expected_sources = outbox.treated_sources()
                    pg_ids = set(expected_sources)
                    actual_sources = graph.treated_source_ids()
                    counts = Counter({f"{d}:{p}": len(edges) for (d, p), edges in actual_sources.items()})
                    wrong.update(shape_errors[name])
                    for (doctor_id, patient_id), memberships in actual_sources.items():
                        pair = f"{doctor_id}:{patient_id}"
                        if pair in expected_sources and any(sorted(ids) != expected_sources[pair] for ids in memberships):
                            outdated.add(pair)
                else:
                    key_type = projection_key_type(table)
                    invalid = graph.invalid_key_items(name, key, key_type, relationship=kind == "rel")
                    if kind == "node":
                        pg_ids = set(outbox.ids(table, key))
                        counts = Counter(graph.counts_by_id(name, key, key_type))
                    else:
                        left, right = RELATIONSHIP_ENDPOINTS.get(table, ("route", None))
                        expected = outbox.relationship_endpoints(
                            table, key, PROJECTION[left][1:], PROJECTION[right][1:] if right is not None else None,
                        )
                        pg_ids = set(expected)
                        rows = graph.row_edges(name, key, node_keys)
                        counts = Counter(row_id for row_id, _ in rows)
                        wrong = {row_id for row_id, endpoints in rows if row_id in expected and endpoints != expected[row_id]}
                graph_ids = set(counts)
                missing = sorted(pg_ids - graph_ids, key=_id_order)
                orphaned = sorted(graph_ids - pg_ids, key=_id_order)
                duplicated = sorted((k for k, count in counts.items() if count > 1), key=_id_order)
                if body.requeue and table != "trip":
                    requeued += outbox.enqueue(REPAIR_INVALID_KEY, [dumps([table, id_]) for id_ in invalid], "delete")
                    duplicates = set(duplicated) & pg_ids
                    if kind == "node":
                        requeued += outbox.enqueue(
                            REPAIR_DUPLICATE_NODE, [dumps([table, id_]) for id_ in sorted(duplicates)], "upsert",
                        )
                        repairs[entity].update(missing)
                        repairs[entity].difference_update(set(orphaned) | duplicates)
                    else:
                        updates = set(missing) | duplicates | (wrong & pg_ids) | outdated
                        requeued += outbox.enqueue(entity, sorted(updates, key=_id_order), "upsert")
                    requeued += outbox.enqueue(entity, orphaned, "delete")
                if kind == "node":
                    labels.append(LabelDifference(
                        label=name, postgres_count=len(pg_ids), graph_count=sum(counts.values()) + len(invalid),
                        missing_in_graph=missing[:LIST_LIMIT], orphaned_in_graph=orphaned[:LIST_LIMIT],
                        duplicated_in_graph=duplicated[:LIST_LIMIT], invalid_keys_in_graph=sorted(invalid)[:LIST_LIMIT],
                    ))
                else:
                    relationships.append(RelationshipDifference(
                        type=name, missing_in_graph=len(missing), orphaned_in_graph=len(orphaned),
                        duplicated_in_graph=duplicated[:LIST_LIMIT], invalid_keys_in_graph=sorted(invalid)[:LIST_LIMIT],
                        wrong_endpoints_in_graph=sorted(wrong)[:LIST_LIMIT], outdated_source_ids_in_graph=sorted(outdated)[:LIST_LIMIT],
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
