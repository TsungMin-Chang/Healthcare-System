"""PostgreSQL repository for `plan_change_log`.

Requirements: SY-001

Append-only (the application role has no UPDATE or DELETE on the table). Write the log row in
the same transaction as the plan change it describes, so a change is never applied without its
log row and a log row never describes a change that was rolled back. `changed_at` comes from
the database clock (SY-004).
"""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

_COLUMNS = "change_id, trigger_type, trigger_ref, old_plan, new_plan, approved_by, changed_at"


class PlanChangeRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def append(
        self,
        trigger_type: str,
        trigger_ref: str | None,
        old_plan: dict[str, Any] | None,
        new_plan: dict[str, Any],
        approved_by: int | None,
    ) -> int:
        """Log one plan change. `approved_by` None = applied automatically by the system."""
        return self.session.execute(
            text(
                "INSERT INTO plan_change_log (trigger_type, trigger_ref, old_plan, new_plan, approved_by)"
                " VALUES (:trigger_type, :trigger_ref, CAST(:old_plan AS jsonb), CAST(:new_plan AS jsonb), :approved_by)"
                " RETURNING change_id"
            ),
            {
                "trigger_type": trigger_type,
                "trigger_ref": trigger_ref,
                "old_plan": _json(old_plan),
                "new_plan": _json(new_plan),
                "approved_by": approved_by,
            },
        ).scalar_one()

    def get(self, change_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {_COLUMNS} FROM plan_change_log WHERE change_id = :change_id"), {"change_id": change_id}
        ).first()

    def search(
        self,
        *,
        trigger_type: str | None,
        changed_from: datetime | None,
        changed_before: datetime | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Row], int]:
        values = {"trigger_type": trigger_type, "changed_from": changed_from, "changed_before": changed_before}
        params = {name: value for name, value in values.items() if value is not None}
        clauses = {
            "trigger_type": "trigger_type = :trigger_type",
            "changed_from": "changed_at >= :changed_from",
            "changed_before": "changed_at < :changed_before",
        }
        where = " WHERE " + " AND ".join(clauses[name] for name in params) if params else ""
        total = self.session.execute(text(f"SELECT count(*) FROM plan_change_log{where}"), params).scalar_one()
        rows = self.session.execute(
            text(
                f"SELECT {_COLUMNS} FROM plan_change_log{where}"
                " ORDER BY changed_at DESC, change_id DESC LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": limit, "offset": offset},
        )
        return list(rows), total


def _json(plan: dict[str, Any] | None) -> str | None:
    # default=str: datetimes, dates and Decimals in a plan snapshot are stored as their ISO / text form.
    return None if plan is None else json.dumps(plan, default=str, ensure_ascii=False)
