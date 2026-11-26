"""PostgreSQL repository for `emergency_alert`, `dispatch`.

Requirements: RT-005, RT-006
"""

from app.repositories.postgres.base import PostgresRepository


class AlertRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).
