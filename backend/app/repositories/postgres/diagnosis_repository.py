"""PostgreSQL repository for `diagnosis`, `diagnosis_medication`, `diagnosis_update`.

Requirements: RD-001, RD-002, RD-005, RD-007, DM-005

The application role cannot SELECT clinical content (RD-009). It sees only the id and ownership
columns (`owner`, `ids_for_patient`); everything else is read through the logged functions
`read_diagnoses` and `read_status_changes`, which write an `access_log` row per record.
Inserts and updates are logged by the `diagnosis_access_log` trigger, status changes are
recorded by `diagnosis_status_history`, and `retention_until` is set by `diagnosis_retention`.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Row, text

from app.core.database import set_transaction_setting
from app.repositories.postgres.base import PostgresRepository

# Columns a PATCH may change (DiagnosisUpdate); status has its own path (RD-005).
EDITABLE = ("symptoms", "icd10_code", "disease_name", "summary", "treatment")


class DiagnosisRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def owner(self, diagnosis_id: int) -> Row | None:
        """Ids needed for access checks; no clinical content, not logged."""
        return self.session.execute(
            text(
                "SELECT diagnosis_id, patient_id, doctor_id, appointment_id, modality, signed_at"
                " FROM diagnosis WHERE diagnosis_id = :id"
            ),
            {"id": diagnosis_id},
        ).one_or_none()

    def ids_for_patient(self, patient_id: int) -> list[int]:
        rows = self.session.execute(
            text("SELECT diagnosis_id FROM diagnosis WHERE patient_id = :id ORDER BY diagnosis_id"), {"id": patient_id}
        )
        return list(rows.scalars())

    def exists_for_appointment(self, appointment_id: int) -> bool:
        return bool(
            self.session.execute(
                text("SELECT EXISTS (SELECT 1 FROM diagnosis WHERE appointment_id = :id)"), {"id": appointment_id}
            ).scalar_one()
        )

    def read(
        self,
        *,
        patient_id: int | None = None,
        diagnosis_id: int | None = None,
        modality: str | None = None,
        status: str | None = None,
    ) -> list[Row]:
        """Logged read (RD-001): remote first, then by diagnosed_at; one 'view' row per diagnosis."""
        return list(
            self.session.execute(
                text(
                    "SELECT * FROM read_diagnoses(CAST(:patient_id AS int), CAST(:diagnosis_id AS int),"
                    " CAST(:modality AS text), CAST(:status AS text))"
                ),
                {"patient_id": patient_id, "diagnosis_id": diagnosis_id, "modality": modality, "status": status},
            )
        )

    def insert(self, values: Mapping[str, Any]) -> int:
        return self.session.execute(
            text(
                "INSERT INTO diagnosis (patient_id, doctor_id, appointment_id, modality, diagnosed_at, symptoms,"
                " icd10_code, disease_name, summary, treatment, identity_check_method, is_human_trial)"
                " VALUES (:patient_id, :doctor_id, :appointment_id, :modality,"
                " coalesce(CAST(:diagnosed_at AS timestamptz), now()), :symptoms, :icd10_code, :disease_name,"
                " :summary, :treatment, :identity_check_method, :is_human_trial)"
                " RETURNING diagnosis_id"
            ),
            dict(values),
        ).scalar_one()

    def update_content(self, diagnosis_id: int, values: Mapping[str, Any]) -> None:
        columns = [name for name in EDITABLE if name in values]
        assignments = ", ".join(f"{name} = :{name}" for name in columns)
        self.session.execute(
            text(f"UPDATE diagnosis SET {assignments + ', ' if assignments else ''}updated_at = now() WHERE diagnosis_id = :id"),
            {**{name: values[name] for name in columns}, "id": diagnosis_id},
        )

    def set_medications(self, diagnosis_id: int, medications: Sequence[Mapping[str, Any]]) -> None:
        self.session.execute(
            text("SELECT set_diagnosis_medications(:id, CAST(:medications AS jsonb))"),
            {"id": diagnosis_id, "medications": json.dumps([dict(m) for m in medications])},
        )

    def set_status(self, diagnosis_id: int, status: str, note: str | None) -> None:
        """The status trigger writes the diagnosis_update row with this note (RD-005)."""
        set_transaction_setting(self.session, "status_note", note)
        self.session.execute(
            text("UPDATE diagnosis SET status = :status, updated_at = now() WHERE diagnosis_id = :id"),
            {"id": diagnosis_id, "status": status},
        )

    def status_changes(self, diagnosis_id: int) -> list[Row]:
        """Logged read of the status history (RD-005)."""
        return list(self.session.execute(text("SELECT * FROM read_status_changes(:id)"), {"id": diagnosis_id}))
