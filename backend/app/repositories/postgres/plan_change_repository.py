"""PostgreSQL repository for `plan_change_log`.

Requirements: SY-001

Append-only. Write the log row in the same transaction as the plan change.
"""

import json
from datetime import datetime

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, get_row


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
                "old_plan": json.dumps(old_plan, default=str) if old_plan is not None else None,
                "new_plan": json.dumps(new_plan, default=str),
                "approved_by": approved_by,
            },
        ).scalar_one()

    # ------------------------------------------------------------ read (SY-001 history)
    SELECT = "SELECT change_id, trigger_type, trigger_ref, old_plan, new_plan, approved_by, changed_at FROM plan_change_log"

    def get(self, change_id: int) -> Row | None:
        return get_row(self.session, self.SELECT, "change_id", change_id)

    def search(
        self, trigger_type: str | None, changed_from: datetime | None, changed_before: datetime | None,
        limit: int, offset: int,
    ) -> tuple[list[Row], int]:
        where, params = [], {}
        if trigger_type is not None:
            where.append("trigger_type = :trigger")
            params["trigger"] = trigger_type
        if changed_from is not None:
            where.append("changed_at >= :changed_from")
            params["changed_from"] = changed_from
        if changed_before is not None:
            where.append("changed_at < :changed_before")
            params["changed_before"] = changed_before
        return fetch_page(self.session, self.SELECT, where, params, "changed_at DESC, change_id DESC", limit, offset)
