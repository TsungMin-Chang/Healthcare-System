"""PostgreSQL repository for `graph_sync_outbox`.

Requirements: GFR-004, GFR-005, GFR-006

Rows are written by triggers in the same transaction as the source change. The worker claims
pending rows with `FOR UPDATE SKIP LOCKED` in `event_id` order.
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page

EVENT_COLUMNS = "event_id, entity, entity_id, op, status, attempts, last_error, created_at, processed_at"
UNRESOLVED_EVENTS = """
    SELECT event.entity || ':' || event.entity_id AS key
    FROM graph_sync_outbox AS event
    WHERE event.status IN ('pending', 'failed')
      AND (CAST(:entities AS text[]) IS NULL OR event.entity = ANY(:entities))
      AND NOT EXISTS (
          SELECT 1 FROM graph_sync_outbox AS newer
          WHERE newer.entity = event.entity AND newer.entity_id = event.entity_id
            AND newer.event_id > event.event_id AND newer.status = 'done'
      )
"""


class OutboxRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ used by the sync worker
    def claim_pending(self, limit: int) -> list[Row]:
        """Oldest pending events, locked so two workers never take the same one."""
        return list(
            self.session.execute(
                text(
                    f"SELECT {EVENT_COLUMNS} FROM graph_sync_outbox WHERE status = 'pending' "
                    "ORDER BY event_id LIMIT :n FOR UPDATE SKIP LOCKED"
                ),
                {"n": limit},
            ).all()
        )

    def mark_done(self, event_id: int) -> None:
        self.session.execute(
            text("UPDATE graph_sync_outbox SET status = 'done', processed_at = now(), last_error = NULL WHERE event_id = :id"),
            {"id": event_id},
        )

    def mark_failed(self, event_id: int, error: str) -> None:
        self.session.execute(
            text(
                "UPDATE graph_sync_outbox SET status = 'failed', attempts = attempts + 1, last_error = :err, "
                "processed_at = now() WHERE event_id = :id"
            ),
            {"id": event_id, "err": error[:2000]},
        )

    # ------------------------------------------------------------ status for the admin page (GFR-004, GFR-005)
    def status_counts(self) -> dict[str, int]:
        rows = self.session.execute(text("SELECT status, count(*) AS n FROM graph_sync_outbox GROUP BY status")).all()
        return {r.status: r.n for r in rows}

    def times(self) -> Row:
        """oldest_pending_at, last_processed_at, lag_seconds (age of the oldest pending event)."""
        return self.session.execute(
            text(
                "SELECT min(created_at) FILTER (WHERE status = 'pending') AS oldest_pending_at, "
                "       max(processed_at) AS last_processed_at, "
                "       extract(epoch FROM now() - min(created_at) FILTER (WHERE status = 'pending'))::float AS lag_seconds "
                "  FROM graph_sync_outbox"
            )
        ).one()

    def get(self, event_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {EVENT_COLUMNS} FROM graph_sync_outbox WHERE event_id = :id"), {"id": event_id}
        ).one_or_none()

    def search(self, status: str | None, entity: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        where, params = [], {}
        if status:
            where.append("status = :status")
            params["status"] = status
        if entity:
            where.append("entity = :entity")
            params["entity"] = entity
        return fetch_page(
            self.session, f"SELECT {EVENT_COLUMNS} FROM graph_sync_outbox", where, params, "event_id DESC", limit, offset
        )

    def retry(self, event_id: int) -> Row | None:
        """Failed -> pending again (attempts are kept). None if the event is not failed."""
        return self.session.execute(
            text(
                "UPDATE graph_sync_outbox SET status = 'pending', processed_at = NULL "
                f"WHERE event_id = :id AND status = 'failed' RETURNING {EVENT_COLUMNS}"
            ),
            {"id": event_id},
        ).one_or_none()

    def unresolved_keys(self, entities: tuple[str, ...] | None = None) -> set[str]:
        """GFR-005: records that may still differ from the graph."""
        return set(self.session.execute(text(UNRESOLVED_EVENTS), {
            "entities": list(entities) if entities is not None else None,
        }).scalars())

    def stale_entities(self, keys: list[tuple[str, str]]) -> list[str]:
        """Which of the requested records still have unresolved events."""
        if not keys:
            return []
        entities = tuple({entity for entity, _ in keys})
        return sorted(self.unresolved_keys(entities) & {f"{entity}:{source_id}" for entity, source_id in keys})

    # ------------------------------------------------------------ reconciliation (GFR-006)
    def table_exists(self, table: str) -> bool:
        return self.session.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": f"public.{table}"}).scalar_one()

    def ids(self, table: str, key: str) -> list[str]:
        """Every primary key of a projected table, as text (table and key come from the projection map)."""
        predicate = " WHERE num_nonnulls(appointment_id, alert_id) > 0" if table == "route_stop" else ""
        return list(self.session.execute(text(f"SELECT {key}::text FROM {table}{predicate}")).scalars())

    def link_ids(self, table: str, key: str, foreign_key: str) -> set[str]:
        """Relationship keys from a node's source row; identifiers are chosen by the projection map."""
        return set(self.session.execute(text(f"""
            SELECT {key}::text || ':' || {foreign_key}::text FROM {table} WHERE {foreign_key} IS NOT NULL
        """)).scalars())

    def spatial_link_ids(self, relationship: str) -> set[str]:
        queries = {
            "IN_AREA": "SELECT l.location_id::text || ':' || a.area_id::text "
                       "FROM location l JOIN area a ON ST_Covers(a.geom, l.geom)",
            "AFFECTS": "SELECT t.traffic_event_id::text || ':' || r.route_id::text "
                       "FROM traffic_event t JOIN route r ON ST_Intersects(t.geom, r.geom)",
        }
        return set(self.session.execute(text(queries[relationship])).scalars())

    def treated_sources(self) -> dict[str, list[int]]:
        rows = self.session.execute(text("""
            SELECT doctor_id::text || ':' || patient_id::text AS pair,
                   array_agg(diagnosis_id ORDER BY diagnosis_id) AS diagnosis_ids
            FROM diagnosis GROUP BY doctor_id, patient_id
        """))
        return {row.pair: row.diagnosis_ids for row in rows}

    def relationship_endpoints(self, table: str, row_key: str, source: tuple[str, str],
                               target: tuple[str, str] | None) -> dict[str, tuple[str, int, str, int]]:
        source_label, source_key = source
        if target is None:
            rows = self.session.execute(text("""
                SELECT route_stop_id, route_id,
                       CASE WHEN appointment_id IS NOT NULL THEN 'Appointment' ELSE 'EmergencyAlert' END,
                       COALESCE(appointment_id, alert_id)
                FROM route_stop WHERE appointment_id IS NOT NULL OR alert_id IS NOT NULL
            """))
            return {str(row_id): (source_label, left, label, right) for row_id, left, label, right in rows}
        target_label, target_key = target
        rows = self.session.execute(text(f"SELECT {row_key}, {source_key}, {target_key} FROM {table}"))
        return {str(row_id): (source_label, left, target_label, right) for row_id, left, right in rows}

    def enqueue(self, entity: str, entity_ids: list[str], op: str) -> int:
        """Queue repair events for the sync worker."""
        if not entity_ids:
            return 0
        self.session.execute(
            text(
                "INSERT INTO graph_sync_outbox (entity, entity_id, op) "
                "SELECT :entity, unnest(CAST(:ids AS text[])), :op"
            ),
            {"entity": entity, "ids": entity_ids, "op": op},
        )
        return len(entity_ids)
