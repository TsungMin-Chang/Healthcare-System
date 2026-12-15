"""PostgreSQL repository for `consent`, `processing_purpose`.

Requirements: RD-006, DM-006, DM-007

Consents are never deleted (the application role has no DELETE); withdrawal sets `withdrawn_at`.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

_COLUMNS = (
    "consent_id, patient_id, appointment_id, consent_type, purpose_code, given_by_name, relationship, method,"
    " given_at, withdrawn_at"
)


class ConsentRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def list_for_patient(self, patient_id: int) -> list[Row]:
        return list(
            self.session.execute(
                text(f"SELECT {_COLUMNS} FROM consent WHERE patient_id = :id ORDER BY given_at, consent_id"),
                {"id": patient_id},
            )
        )

    def get(self, consent_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {_COLUMNS} FROM consent WHERE consent_id = :id"), {"id": consent_id}
        ).one_or_none()

    def insert(self, values: Mapping[str, Any]) -> Row:
        """`given_at` is the database time (SY-004)."""
        return self.session.execute(
            text(
                "INSERT INTO consent (patient_id, appointment_id, consent_type, purpose_code, given_by_name,"
                " relationship, method, proof, given_at)"
                " VALUES (:patient_id, :appointment_id, :consent_type, :purpose_code, :given_by_name,"
                f" :relationship, :method, :proof, now()) RETURNING {_COLUMNS}"
            ),
            dict(values),
        ).one()

    def withdraw(self, consent_id: int) -> Row:
        return self.session.execute(
            text(
                "UPDATE consent SET withdrawn_at = now(), updated_at = now() WHERE consent_id = :id"
                f" RETURNING {_COLUMNS}"
            ),
            {"id": consent_id},
        ).one()

    def active_consent(self, patient_id: int, consent_type: str, appointment_id: int | None) -> int | None:
        """DM-007: the consent_id that covers this scope now, via the database function `has_consent`."""
        return self.check(patient_id, consent_type, appointment_id)[0]

    def active_consent_given_by(
        self, patient_id: int, consent_type: str, appointment_id: int | None, at: datetime | None
    ) -> int | None:
        """Like `active_consent`, but the consent must have been given no later than `at` (default: now).

        RD-002: a remote diagnosis needs the telemedicine consent before the call, so a consent given
        after the diagnosis time does not count.
        """
        return self.session.execute(
            text(
                "SELECT c.consent_id FROM consent c"
                " WHERE c.patient_id = :patient_id AND c.consent_type = :consent_type AND c.withdrawn_at IS NULL"
                "   AND c.given_at <= coalesce(CAST(:at AS timestamptz), now())"
                "   AND (c.appointment_id IS NULL OR c.appointment_id = :appointment_id)"
                " ORDER BY c.given_at DESC, c.consent_id DESC LIMIT 1"
            ),
            {"patient_id": patient_id, "consent_type": str(consent_type), "appointment_id": appointment_id, "at": at},
        ).scalar_one_or_none()

    def check(self, patient_id: int, consent_type: str, appointment_id: int | None) -> tuple[int | None, datetime]:
        """(consent_id or None, database time of the check)."""
        row = self.session.execute(
            text("SELECT has_consent(:patient_id, CAST(:appointment_id AS int), :consent_type), now()"),
            {"patient_id": patient_id, "appointment_id": appointment_id, "consent_type": str(consent_type)},
        ).one()
        return row[0], row[1]

    def purpose_exists(self, purpose_code: str) -> bool:
        return bool(
            self.session.execute(
                text("SELECT EXISTS (SELECT 1 FROM processing_purpose WHERE purpose_code = :code)"),
                {"code": purpose_code},
            ).scalar_one()
        )

    # ---------------------------------------------------------------- processing purposes (DM-006)
    def list_purposes(self) -> list[Row]:
        """All processing purposes with their lawful basis."""
        return list(
            self.session.execute(
                text("SELECT purpose_code, description, lawful_basis, updated_at FROM processing_purpose ORDER BY purpose_code")
            )
        )

    def insert_purpose(self, purpose_code: str, description: str, lawful_basis: str) -> Row:
        """A new purpose; a repeated code raises IntegrityError (the primary key)."""
        return self.session.execute(
            text(
                "INSERT INTO processing_purpose (purpose_code, description, lawful_basis)"
                " VALUES (:purpose_code, :description, :lawful_basis)"
                " RETURNING purpose_code, description, lawful_basis, updated_at"
            ),
            {"purpose_code": purpose_code, "description": description, "lawful_basis": lawful_basis},
        ).one()
