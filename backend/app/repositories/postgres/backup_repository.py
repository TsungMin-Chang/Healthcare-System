"""PostgreSQL repository for `backup_log`.

Requirements: DM-009

Append-only.
"""

from app.repositories.postgres.base import PostgresRepository


class BackupRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).
