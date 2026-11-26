"""PostgreSQL repository for `notification`.

Requirements: RT-011, RT-012
"""

from app.repositories.postgres.base import PostgresRepository


class NotificationRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).
