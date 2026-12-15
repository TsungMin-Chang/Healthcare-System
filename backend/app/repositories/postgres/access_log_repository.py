"""PostgreSQL repository for `access_log`.

Requirements: RD-009

Append-only: the application role cannot INSERT, UPDATE or DELETE here. Allowed accesses are
logged by the database (logged read functions and triggers); denied attempts go through
`log_denied_access`. Timestamps come from the database.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class AccessLogRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def log_denied(self, action: str, diagnosis_id: int | None, evidence_id: int | None) -> None:
        self.session.execute(
            text("SELECT log_denied_access(:action, CAST(:diagnosis_id AS int), CAST(:evidence_id AS int))"),
            {"action": action, "diagnosis_id": diagnosis_id, "evidence_id": evidence_id},
        )

    def viewers(self, evidence_ids: Sequence[int]) -> list[Row]:
        """RD-001: who viewed or downloaded each file, and when."""
        if not evidence_ids:
            return []
        return list(
            self.session.execute(
                text(
                    "SELECT l.evidence_id, l.user_id, u.username, u.role, l.action, l.accessed_at"
                    " FROM access_log l JOIN app_user u ON u.user_id = l.user_id"
                    " WHERE l.evidence_id = ANY (CAST(:ids AS int[])) AND l.action IN ('view', 'download')"
                    " AND l.outcome = 'allowed'"
                    " ORDER BY l.accessed_at, l.log_id"
                ),
                {"ids": list(evidence_ids)},
            )
        )

    def search(
        self,
        *,
        diagnosis_id: int | None = None,
        evidence_id: int | None = None,
        user_id: int | None = None,
        action: str | None = None,
        outcome: str | None = None,
        accessed_from: datetime | None = None,
        accessed_before: datetime | None = None,
        limit: int,
        offset: int,
    ) -> tuple[list[Row], int]:
        filters = {
            "l.diagnosis_id = :diagnosis_id": diagnosis_id,
            "l.evidence_id = :evidence_id": evidence_id,
            "l.user_id = :user_id": user_id,
            "l.action = :action": action,
            "l.outcome = :outcome": outcome,
            "l.accessed_at >= :accessed_from": accessed_from,
            "l.accessed_at < :accessed_before": accessed_before,
        }
        clauses = [clause for clause, value in filters.items() if value is not None]
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        params = {
            "diagnosis_id": diagnosis_id,
            "evidence_id": evidence_id,
            "user_id": user_id,
            "action": action,
            "outcome": outcome,
            "accessed_from": accessed_from,
            "accessed_before": accessed_before,
        }
        params = {name: value for name, value in params.items() if value is not None}
        total = self.session.execute(text(f"SELECT count(*) FROM access_log l{where}"), params).scalar_one()
        rows = self.session.execute(
            text(
                "SELECT l.log_id, l.user_id, u.username, u.role, l.diagnosis_id, l.evidence_id, l.action, l.outcome,"
                " l.purpose_code, l.accessed_at, host(l.ip_address) AS ip_address"
                f" FROM access_log l LEFT JOIN app_user u ON u.user_id = l.user_id{where}"
                " ORDER BY l.accessed_at DESC, l.log_id DESC LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": limit, "offset": offset},
        )
        return list(rows), total
