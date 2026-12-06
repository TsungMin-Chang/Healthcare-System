"""Neo4j read queries for graph exploration (GFR-012).

`MATCH p = (n:<Label> {<key>: $id})-[r*1..2]-(m) WHERE ... RETURN p LIMIT $max_nodes`,
filtered by relationship type and date. Returns record IDs only, never clinical content.
"""

from datetime import datetime

from neo4j import Driver

from app.core.graph import read_session
from app.schemas.graph import GraphEdge, GraphNeighborhood, GraphNode
from app.workers.outbox_sync import PROJECTION

# GraphEntityType -> (label, key property = PostgreSQL primary key)
START_NODES: dict[str, tuple[str, str]] = {
    "patient": ("Patient", "patient_id"),
    "appointment": ("Appointment", "appointment_id"),
    "patrol_car": ("PatrolCar", "patrol_car_id"),
}
NODE_ENTITIES = {name: entity for entity, (kind, name, _) in PROJECTION.items() if kind == "node"}
RELATIONSHIP_ENTITIES = {
    name: (entity, key) for entity, (kind, name, key) in PROJECTION.items() if kind == "rel"
}


class ExplorationGraphRepository:
    def __init__(self, driver: Driver, database: str) -> None:
        self._driver = driver
        self._database = database

    def neighborhood(
        self, entity_type: str, entity_id: int, depth: int, max_nodes: int,
        relationship_types: list[str] | None, starts_from: datetime | None, starts_before: datetime | None,
        *, keys: dict[str, str], allowed: dict[str, list[int]] | None,
    ) -> tuple[GraphNeighborhood, set[str]] | None:
        label, key = START_NODES[entity_type]
        hops = {1: "1", 2: "1..2"}[depth]
        path_limit = max_nodes * max_nodes + 1
        with read_session(self._driver, self._database) as session:
            result = session.run(f"""
                MATCH (center:{label} {{{key}: $id}})
                OPTIONAL MATCH p = (center)-[*{hops}]-(neighbor)
                WHERE all(n IN nodes(p) WHERE
                    size(labels(n)) = 1
                    AND n[$keys[head(labels(n))]] IS NOT NULL
                    AND ($allowed IS NULL OR NOT head(labels(n)) IN keys($allowed)
                         OR n[$keys[head(labels(n))]] IN $allowed[head(labels(n))]))
                  AND all(r IN relationships(p) WHERE $types IS NULL OR type(r) IN $types)
                  AND all(t IN [n IN nodes(p) |
                        coalesce(n.scheduled_start, n.starts_at, n.reported_at)] +
                      [r IN relationships(p) | coalesce(r.eta, r.shift_start)] WHERE t IS NULL
                        OR (($from IS NULL OR t >= datetime($from))
                            AND ($before IS NULL OR t < datetime($before))))
                RETURN center, p
                ORDER BY length(p), elementId(neighbor)
                LIMIT $limit
            """, id=entity_id, keys=keys, allowed=allowed, types=relationship_types,
                **{"from": starts_from.isoformat() if starts_from else None,
                   "before": starts_before.isoformat() if starts_before else None, "limit": path_limit})
            records = list(result)
        if not records:
            return None

        def to_node(node) -> GraphNode:
            node_label = next(iter(node.labels))
            source_id = node[keys[node_label]]
            return GraphNode(id=f"{node_label}:{source_id}", label=node_label, source_id=source_id)

        center = to_node(records[0]["center"])
        nodes = {center.id: center}
        edges: dict[str, GraphEdge] = {}
        projected_keys = {f"{NODE_ENTITIES[center.label]}:{center.source_id}"}
        truncated = len(records) == path_limit
        for row in records:
            path = row["p"]
            if path is None:
                continue
            for raw_node in path.nodes[1:]:
                node_label = next(iter(raw_node.labels))
                projected_keys.add(f"{NODE_ENTITIES[node_label]}:{raw_node[keys[node_label]]}")
            for edge in path.relationships:
                if edge.type == "TREATED":
                    projected_keys.update(f"diagnosis:{source_id}" for source_id in edge.get("diagnosis_ids", []))
                    doctor_id, patient_id = edge.start_node.get("doctor_id"), edge.end_node.get("patient_id")
                    if doctor_id is not None and patient_id is not None:
                        projected_keys.add(f"diagnosis_pair:{doctor_id}:{patient_id}")
                elif edge.type in RELATIONSHIP_ENTITIES:
                    entity, key = RELATIONSHIP_ENTITIES[edge.type]
                    source_id = edge.get(key)
                    if source_id is not None:
                        projected_keys.add(f"{entity}:{source_id}")
            for edge, raw_node in zip(path.relationships, path.nodes[1:], strict=True):
                node = to_node(raw_node)
                if node.id not in nodes and len(nodes) == max_nodes:
                    truncated = True
                    break
                nodes[node.id] = node
                edges[edge.element_id] = GraphEdge(
                    id=edge.element_id, type=edge.type, source=to_node(edge.start_node).id,
                    target=to_node(edge.end_node).id,
                )
        return GraphNeighborhood(
            center=center, nodes=list(nodes.values()), edges=list(edges.values()), depth=depth, truncated=truncated,
        ), projected_keys
