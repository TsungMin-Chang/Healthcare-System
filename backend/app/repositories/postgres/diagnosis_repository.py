"""PostgreSQL repository for `diagnosis`, `diagnosis_medication`, `diagnosis_update`.

Requirements: RD-001, RD-002, RD-005, RD-007, DM-005

Clinical reads must go through a logged read function (RD-009), not plain SELECTs.
`retention_until` is set by the `diagnosis_retention` trigger (DM-001).
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class DiagnosisRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def timeline(self, patient_id: int, reader_user_id: int, modality: str | None) -> list[Row]:
        raise NotImplementedError

    def insert(self, values: Mapping[str, Any], medications: list[Mapping[str, Any]]) -> Row:
        raise NotImplementedError
