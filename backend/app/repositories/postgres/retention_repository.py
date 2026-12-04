"""PostgreSQL repository for `retention_rule`, `destruction_request`, `destruction_log`.

Requirements: DM-001, DM-002, DM-003, DM-004, DM-012

The `block_early_delete` trigger refuses deletes before `retention_until`.
"""

from datetime import date

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class RetentionRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def expiring_within(self, days: int) -> list[Row]:
        raise NotImplementedError

    def list_rules(self) -> list[Row]:
        """ All retention rules, grouped by kind, oldest first (DM-012). """
        sql = text(
            """
            SELECT rule_id, record_kind, min_years, years_after_majority, basis, effective_from, updated_at
            FROM retention_rule
            ORDER BY record_kind, effective_from
            """
        )
        result = self.session.execute(sql)
        return list(result.all())

    def insert_rule(self, record_kind: str, min_years: int, years_after_majority: int, basis: str, effective_from: date) -> Row:
        """ Insert a new retention rule and return the created row (DM-012). """
        sql = text(
            """
            INSERT INTO retention_rule (record_kind, min_years, years_after_majority, basis, effective_from)
            VALUES(:record_kind, :min_years, :years_after_majority, :basis, :effective_from)
            RETURNING rule_id, record_kind, min_years, years_after_majority, basis, effective_from, updated_at
            """
        )
        result = self.session.execute(sql,{"record_kind": record_kind, "min_years": min_years, "years_after_majority": years_after_majority, "basis": basis, "effective_from": effective_from})
        return result.one()

