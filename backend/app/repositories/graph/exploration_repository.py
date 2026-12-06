"""Scoped Neo4j graph exploration over Bolt or the HTTP Query API (GFR-012)."""

from datetime import datetime

from neo4j import Driver

from app.core.config import Settings
from app.core.graph import read_session
from app.core.graph_query_api import run_query_api
from app.schemas.graph import GraphEdge, GraphNode, GraphPath, GraphQueryRead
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
    def __init__(self, driver: Driver, settings: Settings) -> None:
        self._driver = driver
        self._settings = settings

    def neighborhood(
        self, entity_type: str, entity_id: int, depth: int, max_nodes: int,
        relationship_types: list[str] | None, starts_from: datetime | None, starts_before: datetime | None,
        *, keys: dict[str, str], allowed: dict[str, list[int]] | None, use_query_api: bool = False,
    ) -> tuple[GraphQueryRead, set[str]] | None:
        label, key = START_NODES[entity_type]
        hops = {1: "1", 2: "1..2"}[depth]
        path_limit = max_nodes * max_nodes + 1
        statement = f"""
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
                WITH center, p
                ORDER BY length(p), elementId(neighbor)
                LIMIT $limit
                RETURN {{id: '{label}:' + toString(center.{key}), label: '{label}',
                         source_id: center.{key}}} AS center,
                       coalesce([n IN nodes(p)[1..] |
                           {{id: head(labels(n)) + ':' + toString(n[$keys[head(labels(n))]]),
                             label: head(labels(n)), source_id: n[$keys[head(labels(n))]]}}], []) AS nodes,
                       coalesce([r IN relationships(p) |
                           {{id: elementId(r), type: type(r),
                             source: head(labels(startNode(r))) + ':' +
                                 toString(startNode(r)[$keys[head(labels(startNode(r)))]]),
                             target: head(labels(endNode(r))) + ':' +
                                 toString(endNode(r)[$keys[head(labels(endNode(r)))]]),
                             source_key: r[$edge_keys[type(r)]],
                             diagnosis_ids: CASE WHEN type(r) = 'TREATED' THEN r.diagnosis_ids END,
                             doctor_id: CASE WHEN type(r) = 'TREATED' THEN startNode(r).doctor_id END,
                             patient_id: CASE WHEN type(r) = 'TREATED' THEN endNode(r).patient_id END}}], []) AS edges
        """
        parameters = {
            "id": entity_id, "keys": keys, "allowed": allowed, "types": relationship_types,
            "edge_keys": {kind: key for kind, (_, key) in RELATIONSHIP_ENTITIES.items()},
            "from": starts_from.isoformat() if starts_from else None,
            "before": starts_before.isoformat() if starts_before else None, "limit": path_limit,
        }
        if use_query_api:
            records = run_query_api(self._settings, statement, parameters)
        else:
            with read_session(self._driver, self._settings.neo4j_database) as session:
                records = session.run(statement, parameters).data()
        if not records:
            return None

        center = GraphNode.model_validate(records[0]["center"])
        nodes = {center.id: center}
        edges: dict[str, GraphEdge] = {}
        paths: list[GraphPath] = []
        projected_keys = {f"{NODE_ENTITIES[center.label]}:{center.source_id}"}
        truncated = len(records) == path_limit
        for row in records:
            if not row["edges"]:
                continue
            node_ids = [center.id]
            edge_ids = []
            path_nodes = [GraphNode.model_validate(raw_node) for raw_node in row["nodes"]]
            projected_keys.update(f"{NODE_ENTITIES[node.label]}:{node.source_id}" for node in path_nodes)
            for raw_edge in row["edges"]:
                edge_type = raw_edge["type"]
                if edge_type == "TREATED":
                    projected_keys.update(f"diagnosis:{key}" for key in raw_edge["diagnosis_ids"] or [])
                    doctor_id, patient_id = raw_edge["doctor_id"], raw_edge["patient_id"]
                    if doctor_id is not None and patient_id is not None:
                        projected_keys.add(f"diagnosis_pair:{doctor_id}:{patient_id}")
                elif edge_type in RELATIONSHIP_ENTITIES and raw_edge["source_key"] is not None:
                    projected_keys.add(f"{RELATIONSHIP_ENTITIES[edge_type][0]}:{raw_edge['source_key']}")
            for node, raw_edge in zip(path_nodes, row["edges"], strict=True):
                if node.id not in nodes and len(nodes) == max_nodes:
                    truncated = True
                    break
                nodes[node.id] = node
                edge = GraphEdge(**{field: raw_edge[field] for field in ("id", "type", "source", "target")})
                edges[edge.id] = edge
                node_ids.append(node.id)
                edge_ids.append(edge.id)
            if use_query_api and edge_ids:
                paths.append(GraphPath(node_ids=node_ids, edge_ids=edge_ids))
        return GraphQueryRead(
            center=center, nodes=list(nodes.values()), edges=list(edges.values()), paths=paths,
            depth=depth, truncated=truncated,
        ), projected_keys
