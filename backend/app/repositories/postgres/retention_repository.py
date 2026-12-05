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
        """Diagnoses and evidence files whose retention ends within days days (DM-002)."""
        sql = text(
            "SELECT 'diagnosis' AS record_type, d.diagnosis_id AS record_id, d.patient_id, "
            "NULL AS file_type, d.retention_until, "
            "d.retention_until - current_date AS days_left, "
            "dr.request_id AS pending_destruction_request_id "
            "FROM diagnosis d "
            "LEFT JOIN destruction_request dr "
            "ON dr.diagnosis_id = d.diagnosis_id AND dr.status = 'pending' "
            "WHERE d.retention_until BETWEEN current_date AND current_date + CAST(:days AS int) "
            "UNION ALL "
            "SELECT 'evidence', e.evidence_id, COALESCE(d.patient_id, a.patient_id), e.file_type, "
            "COALESCE(e.retention_until, d.retention_until), "
            "COALESCE(e.retention_until, d.retention_until) - current_date, "
            "dr.request_id "
            "FROM evidence_file e "
            "LEFT JOIN diagnosis d ON d.diagnosis_id = e.diagnosis_id "
            "LEFT JOIN appointment a ON a.appointment_id = e.appointment_id "
            "LEFT JOIN destruction_request dr "
            "ON dr.evidence_id = e.evidence_id AND dr.status = 'pending' "
            "WHERE e.deleted_at IS NULL "
            "AND COALESCE(e.retention_until, d.retention_until) "
            "BETWEEN current_date AND current_date + CAST(:days AS int) "
            "ORDER BY days_left"
        )
        return list(self.session.execute(sql, {"days": days}).all())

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

