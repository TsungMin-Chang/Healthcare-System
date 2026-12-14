"""Consent to diagnosis, recording and sharing (RD-006) and the consent check (DM-007).

Consents are kept forever: withdrawal sets `withdrawn_at`, stops future recording and sharing,
and leaves records the law requires to keep untouched (DM-001).
"""

from sqlalchemy import Row
from sqlalchemy.orm import Session

from app.core.audit import AuditContext
from app.core.errors import ApiError, Conflict, Forbidden, NotFound
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.consent_repository import ConsentRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.schemas.diagnosis import ConsentCreate, ConsentRead, ConsentStatus, ConsentStatusQuery
from app.schemas.enums import Role
from app.services.clinical_access import ClinicalAccess


def consent_read(row: Row) -> ConsentRead:
    return ConsentRead(**dict(row._mapping), is_active=row.withdrawn_at is None)


class ConsentService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._consents = ConsentRepository(session)
        self._patients = PatientRepository(session)
        self._appointments = AppointmentRepository(session)
        self._access = ClinicalAccess(session)

    def list(self, patient_id: int, ctx: AuditContext) -> list[ConsentRead]:
        self._require_patient(patient_id)
        self._require_reader(patient_id, ctx)
        return [consent_read(row) for row in self._consents.list_for_patient(patient_id)]

    def give(self, patient_id: int, body: ConsentCreate, ctx: AuditContext) -> ConsentRead:
        self._require_patient(patient_id)
        self._require_self_or_admin(patient_id, ctx)
        if not self._consents.purpose_exists(body.purpose_code):
            raise ApiError(422, "unknown_purpose", f"Unknown processing purpose '{body.purpose_code}' (DM-006).")
        if body.appointment_id is not None:
            appointment = self._appointments.get(body.appointment_id)
            if appointment is None or appointment.patient_id != patient_id:
                raise NotFound(f"Appointment of patient {patient_id}", body.appointment_id)
        row = self._consents.insert(
            {
                "patient_id": patient_id,
                "appointment_id": body.appointment_id,
                "consent_type": body.consent_type.value,
                "purpose_code": body.purpose_code,
                "given_by_name": body.given_by_name,
                "relationship": body.relationship.value,
                "method": body.method.value,
                "proof": body.proof,
            }
        )
        self._session.commit()
        return consent_read(row)

    def withdraw(self, patient_id: int, consent_id: int, ctx: AuditContext) -> ConsentRead:
        self._require_patient(patient_id)
        self._require_self_or_admin(patient_id, ctx)
        consent = self._consents.get(consent_id)
        if consent is None or consent.patient_id != patient_id:
            raise NotFound(f"Consent of patient {patient_id}", consent_id)
        if consent.withdrawn_at is not None:
            raise Conflict("already_withdrawn", f"Consent {consent_id} was withdrawn at {consent.withdrawn_at.isoformat()}.")
        row = self._consents.withdraw(consent_id)
        self._session.commit()
        return consent_read(row)

    def status(self, patient_id: int, query: ConsentStatusQuery, ctx: AuditContext) -> ConsentStatus:
        self._require_patient(patient_id)
        self._require_reader(patient_id, ctx)
        consent_id, checked_at = self._consents.check(patient_id, query.consent_type, query.appointment_id)
        return ConsentStatus(
            patient_id=patient_id,
            consent_type=query.consent_type,
            appointment_id=query.appointment_id,
            active=consent_id is not None,
            consent_id=consent_id,
            checked_at=checked_at,
        )

    # ---------------------------------------------------------------- helpers
    def _require_patient(self, patient_id: int) -> None:
        if self._patients.get(patient_id) is None:
            raise NotFound("Patient", patient_id)

    def _require_reader(self, patient_id: int, ctx: AuditContext) -> None:
        if not self._access.can_access_patient(ctx, patient_id, also=(Role.admin,)):
            raise Forbidden(f"No access to the consents of patient {patient_id}.")

    def _require_self_or_admin(self, patient_id: int, ctx: AuditContext) -> None:
        principal = ctx.principal
        if principal.role != Role.admin and principal.patient_id != patient_id:
            raise Forbidden("Only the patient (or their guardian or agent, on the patient's account) or an administrator can record consent.")
