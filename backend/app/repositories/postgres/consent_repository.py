"""PostgreSQL repository for `consent`, `processing_purpose`.

Requirements: RD-006, DM-006, DM-007
"""

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class ConsentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def active_consent(self, patient_id: int, consent_type: str, appointment_id: int | None) -> Row | None:
        raise NotImplementedError
