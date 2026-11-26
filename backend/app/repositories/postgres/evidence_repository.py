"""PostgreSQL repository for `evidence_file`.

Requirements: RD-003, RD-008, DM-010, DM-011

Metadata only; the encrypted bytes live in the evidence store (`EVIDENCE_DIR`). Never return
`storage_uri` or `encryption_key_id` to clients.
"""

from app.repositories.postgres.base import PostgresRepository


class EvidenceRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).
