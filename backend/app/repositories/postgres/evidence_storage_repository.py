"""PostgreSQL repository for where evidence files are stored (DM-004, DM-010).

The application role may not read `storage_uri` or `encryption_key_id` (RD-009). The integrity check
and destruction get them from the `evidence_storage` function, which logs nothing because they serve
no content; downloads use `open_evidence_file` (evidence_repository.py), which logs them.
"""

from collections.abc import Sequence

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class EvidenceStorageRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def list_active_ids(self) -> list[int]:
        """Every evidence file that is not deleted, oldest first."""
        return list(
            self.session.execute(
                text("SELECT evidence_id FROM evidence_file WHERE deleted_at IS NULL ORDER BY evidence_id")
            ).scalars()
        )

    def get_active(self, evidence_id: int) -> Row | None:
        """storage_uri, encryption_key_id and sha256 of a file that is not deleted."""
        return self.session.execute(
            text(
                "SELECT s.evidence_id, s.storage_uri, s.encryption_key_id, s.sha256"
                " FROM evidence_storage(ARRAY[CAST(:id AS int)]) s"
                " JOIN evidence_file e ON e.evidence_id = s.evidence_id WHERE e.deleted_at IS NULL"
            ),
            {"id": evidence_id},
        ).first()

    def locations(self, evidence_ids: Sequence[int]) -> list[str]:
        """The storage_uri of each of these files, deleted ones included."""
        if not evidence_ids:
            return []
        return list(
            self.session.execute(
                text("SELECT storage_uri FROM evidence_storage(CAST(:ids AS int[])) ORDER BY evidence_id"),
                {"ids": list(evidence_ids)},
            ).scalars()
        )
