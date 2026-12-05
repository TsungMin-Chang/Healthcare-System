"""PostgreSQL repository for `consent`, `processing_purpose`.

Requirements: RD-006, DM-006, DM-007
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class ConsentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def active_consent(self, patient_id: int, consent_type: str, appointment_id: int | None) -> Row | None:
        """The consent that covers this scope right now, or None (DM-007).

        Active = already given and not withdrawn. A consent for this appointment wins over a
        standing one (appointment_id NULL); among equals, the most recent one wins.
        """
        sql = text(
            """
            SELECT consent_id
            FROM consent
            WHERE patient_id = :patient_id
                AND consent_type = :consent_type
                AND withdrawn_at IS NULL
                AND given_at <= now()
                AND (appointment_id IS NULL OR appointment_id = :appointment_id)
            ORDER BY appointment_id IS NULL, given_at DESC
            LIMIT 1
            """
        )
        result = self.session.execute(
            sql,
            {"patient_id": patient_id,
             "consent_type": consent_type,
             "appointment_id": appointment_id,
             },
        )
        return result.one_or_none()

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

    def patient_exists(self, patient_id: int) -> bool:
            """True if the patient exists, so the service can answer 404 (DM-007)."""
            sql = text("SELECT EXISTS (SELECT 1 FROM patient WHERE patient_id = :patient_id)")
            result = self.session.execute(sql, {"patient_id": patient_id})
            return result.scalar_one()