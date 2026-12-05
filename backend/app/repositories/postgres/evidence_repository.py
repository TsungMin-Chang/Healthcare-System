"""PostgreSQL repository for `evidence_file`.

Requirements: RD-003, RD-008, DM-010, DM-011

Metadata only; the encrypted bytes live in the evidence store (`EVIDENCE_DIR`). Never return
`storage_uri` or `encryption_key_id` to clients.
"""

from datetime import datetime

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class EvidenceRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def insert(
        self, diagnosis_id: int | None, appointment_id: int | None, uploaded_by: int, file_type: str,
        storage_uri: str, sha256: str, size_bytes: int, mime_type: str | None, captured_at: datetime,
        encryption_key_id: str,
    ) -> int:
        sql = text(
            "INSERT INTO evidence_file (diagnosis_id, appointment_id, uploaded_by, file_type, storage_uri, "
            "sha256, size_bytes, mime_type, captured_at, encryption_key_id) "
            "VALUES (:diagnosis_id, :appointment_id, :uploaded_by, :file_type, :storage_uri, "
            ":sha256, :size_bytes, :mime_type, :captured_at, :encryption_key_id) "
            "RETURNING evidence_id"
        )
        params = {
            "diagnosis_id": diagnosis_id,
            "appointment_id": appointment_id,
            "uploaded_by": uploaded_by,
            "file_type": file_type,
            "storage_uri": storage_uri,
            "sha256": sha256,
            "size_bytes": size_bytes,
            "mime_type": mime_type,
            "captured_at": captured_at,
            "encryption_key_id": encryption_key_id,
        }
        return self.session.execute(sql, params).scalar_one()

    def get_stored(self, evidence_id: int) -> Row | None:
        """Where the file is and its expected hash (server side only, never sent to clients)."""
        sql = text(
            "SELECT evidence_id, storage_uri, encryption_key_id, sha256, mime_type "
            "FROM evidence_file "
            "WHERE evidence_id = :evidence_id AND deleted_at IS NULL"
        )
        return self.session.execute(sql, {"evidence_id": evidence_id}).first()

    def set_integrity(self, evidence_id: int, integrity_status: str) -> datetime:
        sql = text(
            "UPDATE evidence_file "
            "SET integrity_status = :integrity_status, last_verified_at = now(), updated_at = now() "
            "WHERE evidence_id = :evidence_id "
            "RETURNING last_verified_at"
        )
        params = {"evidence_id": evidence_id, "integrity_status": integrity_status}
        return self.session.execute(sql, params).scalar_one()

    def list_active_ids(self) -> list[int]:
        sql = text("SELECT evidence_id FROM evidence_file WHERE deleted_at IS NULL ORDER BY evidence_id")
        return list(self.session.execute(sql).scalars().all())