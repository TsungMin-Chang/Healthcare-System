"""PostgreSQL repository for `plan_change_log`.

Requirements: SY-001

Append-only. Write the log row in the same transaction as the plan change.
"""

from app.repositories.postgres.base import PostgresRepository


class PlanChangeRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def append(self, trigger_type: str, trigger_ref: str | None, old_plan: dict | None, new_plan: dict, approved_by: int | None) -> int:
        raise NotImplementedError
