"""PostgreSQL repository for `access_log`.

Requirements: RD-009

Append-only (no UPDATE/DELETE). Log denied attempts too; timestamps come from the database.
"""

from app.repositories.postgres.base import PostgresRepository


class AccessLogRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def append(self, user_id: int | None, action: str, outcome: str, diagnosis_id: int | None, evidence_id: int | None, purpose_code: str | None, ip_address: str | None) -> None:
        raise NotImplementedError
