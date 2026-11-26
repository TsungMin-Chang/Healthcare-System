"""PostgreSQL repository for `graph_sync_outbox`.

Requirements: GFR-004, GFR-005

Rows are written by triggers in the same transaction as the source change. The worker claims
pending rows with `FOR UPDATE SKIP LOCKED` in `event_id` order.
"""

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class OutboxRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def claim_pending(self, limit: int) -> list[Row]:
        raise NotImplementedError

    def mark_done(self, event_id: int) -> None:
        raise NotImplementedError

    def mark_failed(self, event_id: int, error: str) -> None:
        raise NotImplementedError

    def status_counts(self) -> dict[str, int]:
        raise NotImplementedError
