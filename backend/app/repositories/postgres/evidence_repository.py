"""PostgreSQL repository for `evidence_file`.

Requirements: RD-003, RD-008, DM-010, DM-011

Metadata only; the encrypted bytes live in the evidence store (`EVIDENCE_DIR`). Metadata is read
through the logged function `read_evidence_files`, and the storage path and key id only through
`open_evidence_file`, which logs a download. Never return `storage_uri` or `encryption_key_id`
to clients. Uploads, edits and deletions are logged by the `evidence_access_log` trigger.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class EvidenceRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def owner(self, evidence_id: int) -> Row | None:
        """Ids needed for access checks (the patient comes from the diagnosis or the appointment)."""
        return self.session.execute(
            text(
                "SELECT e.evidence_id, e.diagnosis_id, e.appointment_id, e.uploaded_by,"
                " e.deleted_at IS NOT NULL AS deleted, coalesce(d.patient_id, a.patient_id) AS patient_id"
                " FROM evidence_file e"
                " LEFT JOIN diagnosis d ON d.diagnosis_id = e.diagnosis_id"
                " LEFT JOIN appointment a ON a.appointment_id = e.appointment_id"
                " WHERE e.evidence_id = :id"
            ),
            {"id": evidence_id},
        ).one_or_none()

    def read(
        self,
        *,
        diagnosis_ids: Sequence[int] | None = None,
        appointment_id: int | None = None,
        evidence_id: int | None = None,
    ) -> list[Row]:
        """Logged read: one 'view' row per file returned."""
        return list(
            self.session.execute(
                text(
                    "SELECT * FROM read_evidence_files(CAST(:diagnosis_ids AS int[]), CAST(:appointment_id AS int),"
                    " CAST(:evidence_id AS int))"
                ),
                {
                    "diagnosis_ids": list(diagnosis_ids) if diagnosis_ids is not None else None,
                    "appointment_id": appointment_id,
                    "evidence_id": evidence_id,
                },
            )
        )

    def insert(self, values: Mapping[str, Any]) -> int:
        return self.session.execute(
            text(
                "INSERT INTO evidence_file (diagnosis_id, appointment_id, uploaded_by, file_type, storage_uri, sha256,"
                " size_bytes, mime_type, captured_at, encryption_key_id)"
                " VALUES (:diagnosis_id, :appointment_id, :uploaded_by, :file_type, :storage_uri, :sha256,"
                " :size_bytes, :mime_type, :captured_at, :encryption_key_id)"
                " RETURNING evidence_id"
            ),
            dict(values),
        ).scalar_one()

    def attach(self, evidence_id: int, diagnosis_id: int) -> None:
        self.session.execute(
            text("UPDATE evidence_file SET diagnosis_id = :diagnosis_id, updated_at = now() WHERE evidence_id = :id"),
            {"id": evidence_id, "diagnosis_id": diagnosis_id},
        )

    def open(self, evidence_id: int) -> Row | None:
        """Storage path and key id of a file that is not deleted; logs a 'download'."""
        return self.session.execute(
            text("SELECT * FROM open_evidence_file(:id)"), {"id": evidence_id}
        ).one_or_none()

    def set_integrity(self, evidence_id: int, status: str) -> None:
        """Result of a hash check (DM-010); not logged as an edit."""
        self.session.execute(
            text(
                "UPDATE evidence_file SET integrity_status = :status, last_verified_at = now(), updated_at = now()"
                " WHERE evidence_id = :id"
            ),
            {"id": evidence_id, "status": status},
        )
