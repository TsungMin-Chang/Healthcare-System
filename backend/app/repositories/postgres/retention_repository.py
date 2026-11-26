"""PostgreSQL repository for `retention_rule`, `destruction_request`, `destruction_log`.

Requirements: DM-001, DM-002, DM-003, DM-004, DM-012

The `block_early_delete` trigger refuses deletes before `retention_until`.
"""

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class RetentionRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def expiring_within(self, days: int) -> list[Row]:
        raise NotImplementedError
