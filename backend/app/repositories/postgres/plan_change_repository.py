"""PostgreSQL repository for `plan_change_log`.

Requirements: SY-001

Append-only. Write the log row in the same transaction as the plan change.
"""

import json

from sqlalchemy import text

from app.repositories.postgres.base import PostgresRepository


class PlanChangeRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def append(self, trigger_type: str, trigger_ref: str | None, old_plan: dict | None, new_plan: dict, approved_by: int | None) -> int:
        return self.session.execute(
            text("""
                INSERT INTO plan_change_log (trigger_type, trigger_ref, old_plan, new_plan, approved_by)
                VALUES (:trigger_type, :trigger_ref, CAST(:old_plan AS jsonb), CAST(:new_plan AS jsonb), :approved_by)
                RETURNING change_id
            """),
            {
                "trigger_type": trigger_type,
                "trigger_ref": trigger_ref,
                "old_plan": json.dumps(old_plan) if old_plan is not None else None,
                "new_plan": json.dumps(new_plan),
                "approved_by": approved_by,
            },
        ).scalar_one()
