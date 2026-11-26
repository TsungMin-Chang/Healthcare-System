"""PostgreSQL repository for `equipment`.

Requirements: ADM-002
"""

from app.repositories.postgres.base import PostgresRepository


class EquipmentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).
