"""PostgreSQL repository for diagnosis signatures (DM-005).

Reads and writes only the signature columns of `diagnosis`:
record_hash, signature_type, doctor_signature, signed_at.
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class SignatureRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get_signature_state(self, diagnosis_id: int) -> Row | None:
        sql = text(
            "SELECT diagnosis_id, doctor_id, signature_type "
            "FROM diagnosis "
            "WHERE diagnosis_id = :diagnosis_id "
            "FOR UPDATE"
        )
        return self.session.execute(sql, {"diagnosis_id": diagnosis_id}).first()

    def sign(self, diagnosis_id: int, signature_type: str, signature: str) -> Row:
        sql = text(
            "UPDATE diagnosis "
            "SET record_hash = encode(sha256(convert_to(concat_ws('|', "
            "        diagnosis_id, patient_id, doctor_id, appointment_id, modality, "
            "        diagnosed_at, symptoms, icd10_code, disease_name, summary, "
            "        treatment, status, identity_check_method), 'UTF8')), 'hex'), "
            "    signature_type = :signature_type, "
            "    doctor_signature = :signature, "
            "    signed_at = now() "
            "WHERE diagnosis_id = :diagnosis_id "
            "RETURNING diagnosis_id, record_hash, signature_type, signed_at"
        )
        params = {"diagnosis_id": diagnosis_id, "signature_type": signature_type, "signature": signature}
        return self.session.execute(sql, params).one()

    def list_unsigned(self, doctor_id: int | None, overdue_only: bool) -> list[Row]:
        sql = text(
            "SELECT diagnosis_id, doctor_id, patient_id, created_at, signature_type, "
            "       EXTRACT(EPOCH FROM (now() - created_at)) / 3600 AS hours_unsigned, "
            "       created_at < now() - INTERVAL '24 hours' AS overdue "
            "FROM diagnosis "
            "WHERE (signature_type IS NULL OR signature_type = 'institutional') "
            "  AND (CAST(:doctor_id AS int) IS NULL OR doctor_id = :doctor_id) "
            "  AND (NOT :overdue_only OR created_at < now() - INTERVAL '24 hours') "
            "ORDER BY created_at"
        )
        params = {"doctor_id": doctor_id, "overdue_only": overdue_only}
        return list(self.session.execute(sql, params).all())