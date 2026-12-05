"""PostgreSQL repository for `graph_sync_outbox`.

Requirements: GFR-004, GFR-005, GFR-006

Rows are written by triggers in the same transaction as the source change. The worker claims
pending rows with `FOR UPDATE SKIP LOCKED` in `event_id` order.
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page

EVENT_COLUMNS = "event_id, entity, entity_id, op, status, attempts, last_error, created_at, processed_at"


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

    def stale_entities(self, keys: list[tuple[str, str]]) -> list[str]:
        """GFR-005: which of these (entity, id) pairs still have pending or failed events."""
        if not keys:
            return []
        rows = self.session.execute(
            text(
                "SELECT DISTINCT entity || ':' || entity_id AS k FROM graph_sync_outbox "
                "WHERE status <> 'done' AND (entity || ':' || entity_id) = ANY(:keys)"
            ),
            {"keys": [f"{e}:{i}" for e, i in keys]},
        ).all()
        return [r.k for r in rows]

    # ------------------------------------------------------------ reconciliation (GFR-006)
    def table_exists(self, table: str) -> bool:
        return self.session.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": f"public.{table}"}).scalar_one()

    def ids(self, table: str, key: str) -> list[str]:
        """Every primary key of a projected table, as text (table and key come from the projection map)."""
        return [r[0] for r in self.session.execute(text(f"SELECT {key}::text FROM {table}")).all()]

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
