"""PostgreSQL repository for `patient`, `patient_location`.

Requirements: PAT-001, SD-001

The national ID is stored only as `national_id_hash`; never select it into responses.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class PatientRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get(self, patient_id: int) -> Row | None:
        return self.session.execute(
            text(
                "SELECT patient_id, full_name, birth_date, phone, email, identity_verified_at,"
                " emergency_contact_name, emergency_contact_phone, guardian_name, guardian_phone, updated_at"
                " FROM patient WHERE patient_id = :id"
            ),
            {"id": patient_id},
        ).one_or_none()

    def mark_identity_verified(self, patient_id: int) -> None:
        """RD-004: the doctor confirmed the patient's identity before saving a diagnosis."""
        self.session.execute(
            text("UPDATE patient SET identity_verified_at = now(), updated_at = now() WHERE patient_id = :id"),
            {"id": patient_id},
        )

    def search(self, q: str | None, limit: int, offset: int) -> tuple[list[Row], int]:
        raise NotImplementedError

    def create(self, values: Mapping[str, Any]) -> Row:
        raise NotImplementedError

    def add_location(self, patient_id: int, location_id: int, label: str | None, is_primary: bool) -> Row:
        raise NotImplementedError

    def primary_location(self, patient_id: int) -> Row | None:
        raise NotImplementedError
