"""PostgreSQL repository for `consent`, `processing_purpose`.

Requirements: RD-006, DM-006, DM-007
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class ConsentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def active_consent(self, patient_id: int, consent_type: str, appointment_id: int | None) -> Row | None:
        raise NotImplementedError

    def list_purposes(self) -> list[Row]:
        """All processing purposes with their lawful basis (DM-006)."""
        sql = text(
            """
            SELECT purpose_code, description, lawful_basis, updated_at
            FROM processing_purpose
            ORDER BY purpose_code
            """
        )
        result = self.session.execute(sql)
        return list(result.all())

    def insert_purpose(self, purpose_code: str, description: str, lawful_basis: str) -> Row:
        """Insert a new processing purpose and return the created row (DM-006)."""
        sql = text(
            """
            INSERT INTO processing_purpose (purpose_code, description, lawful_basis)
            VALUES (:purpose_code, :description, :lawful_basis)
            RETURNING purpose_code, description, lawful_basis, updated_at
            """
        )
        result = self.session.execute(
            sql,
            {
                "purpose_code": purpose_code,
                "description": description,
                "lawful_basis": lawful_basis
            },
        )
        return result.one()