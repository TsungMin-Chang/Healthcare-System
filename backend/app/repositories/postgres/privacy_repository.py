"""PostgreSQL repository for `privacy_notice`, `notice_ack`.

Requirements: DM-008
"""

from app.repositories.postgres.base import PostgresRepository


class PrivacyRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).
