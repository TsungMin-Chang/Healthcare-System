"""Diagnoses of all three services (RD-001, RD-002, RD-004, RD-005, RD-007) and the access log query (RD-009).

Hospital, home visit and remote diagnoses share the record, retention, signature and logging
rules. The telemedicine rules apply to remote diagnoses only: they need the patient's explicit
consent before the call, and their appointment carries the video-call link (FR v4).

The database does the logging: clinical reads go through logged functions and writes are logged
by triggers, so this layer decides only who may do what. Every method that touches a clinical
record commits, because even a read writes `access_log` rows.
"""

from collections.abc import Mapping

from sqlalchemy import Row
from sqlalchemy.orm import Session

from app.core.audit import AuditContext
from app.core.database import set_audit_context
from app.core.errors import ApiError, Conflict, Forbidden, NotFound
from app.repositories.postgres.access_log_repository import AccessLogRepository
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.consent_repository import ConsentRepository
from app.repositories.postgres.diagnosis_repository import DiagnosisRepository
from app.repositories.postgres.evidence_repository import EvidenceRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.schemas.briefs import DoctorBrief, UserBrief
from app.schemas.common import Page
from app.schemas.diagnosis import (
    AccessLogFilter,
    AccessLogRead,
    DiagnosisCreate,
    DiagnosisRead,
    DiagnosisTimeline,
    DiagnosisTimelineEntry,
    DiagnosisTimelineQuery,
    DiagnosisUpdate,
    StatusChangeCreate,
    StatusChangeRead,
)
from app.schemas.enums import AppointmentStatus, ConsentType, Modality, Role
from app.services.clinical_access import ClinicalAccess
from app.services.evidence_service import evidence_with_viewers

_DIAGNOSIS_COLUMNS = (
    "diagnosis_id", "patient_id", "appointment_id", "modality", "diagnosed_at", "identity_check_method",
    "symptoms", "icd10_code", "disease_name", "summary", "treatment", "medications", "status",
    "signature_type", "signed_at", "is_human_trial", "retention_until", "created_at", "updated_at",
)


def diagnosis_fields(row: Row, video_links: Mapping[int, str]) -> dict:
    """A `read_diagnoses` row as DiagnosisRead fields, with its appointment's video link (remote only)."""
    values = row._mapping
    return {
        **{name: values[name] for name in _DIAGNOSIS_COLUMNS},
        "video_link": video_links.get(values["appointment_id"]),
        "doctor": DoctorBrief(
            doctor_id=values["doctor_id"], full_name=values["doctor_name"], specialty_code=values["specialty_code"]
        ),
        "is_signed": values["signed_at"] is not None,
    }


def require_doctor(ctx: AuditContext) -> int:
    if ctx.principal.role != Role.doctor or ctx.principal.doctor_id is None:
        raise Forbidden("This action needs a doctor account linked to a doctor record.")
    return ctx.principal.doctor_id


class DiagnosisService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._diagnoses = DiagnosisRepository(session)
        self._evidence = EvidenceRepository(session)
        self._consents = ConsentRepository(session)
        self._appointments = AppointmentRepository(session)
        self._patients = PatientRepository(session)
        self._log = AccessLogRepository(session)
        self._access = ClinicalAccess(session)

    # ---------------------------------------------------------------- reads (RD-001, RD-007)
    def timeline(self, patient_id: int, query: DiagnosisTimelineQuery, ctx: AuditContext) -> DiagnosisTimeline:
        """A patient's diagnoses in time order (all services, or one), with evidence files and who viewed each."""
        set_audit_context(self._session, ctx)
        if self._patients.get(patient_id) is None:
            raise NotFound("Patient", patient_id)
        if not self._access.can_access_patient(ctx, patient_id):
            self._access.deny(
                "view",
                [(diagnosis_id, None) for diagnosis_id in self._diagnoses.ids_for_patient(patient_id)],
                f"No access to the records of patient {patient_id}.",
            )
        rows = self._diagnoses.read(
            patient_id=patient_id,
            modality=query.modality.value if query.modality else None,
            status=query.status.value if query.status else None,
        )
        files = evidence_with_viewers(self._evidence, self._log, [row.diagnosis_id for row in rows])
        links = self._appointments.video_links([row.appointment_id for row in rows if row.appointment_id])
        self._session.commit()
        entries = [
            DiagnosisTimelineEntry(**diagnosis_fields(row, links), evidence_files=files.get(row.diagnosis_id, []))
            for row in rows
        ]
        return DiagnosisTimeline(patient_id=patient_id, diagnoses=entries)

    def get(self, diagnosis_id: int, ctx: AuditContext) -> DiagnosisRead:
        set_audit_context(self._session, ctx)
        self._accessible(diagnosis_id, ctx, "view")
        result = self._read_one(diagnosis_id)
        self._session.commit()
        return result

    # ---------------------------------------------------------------- writes (RD-002, RD-004)
    def create(self, body: DiagnosisCreate, ctx: AuditContext) -> DiagnosisRead:
        """Record the diagnosis of an appointment; the service (modality) is the appointment's."""
        doctor_id = require_doctor(ctx)
        if not self._consents.purpose_exists(body.purpose_code):
            raise ApiError(422, "unknown_purpose", f"Unknown processing purpose '{body.purpose_code}' (DM-006).")
        set_audit_context(self._session, ctx.with_purpose(body.purpose_code))

        if self._patients.get(body.patient_id) is None:
            raise NotFound("Patient", body.patient_id)
        appointment = self._appointments.get(body.appointment_id)
        if appointment is None:
            raise NotFound("Appointment", body.appointment_id)
        if appointment.patient_id != body.patient_id:
            raise Conflict("appointment_mismatch", f"Appointment {appointment.appointment_id} is not for patient {body.patient_id}.")
        if appointment.doctor_id != doctor_id:
            raise Forbidden("Only the doctor of the appointment can record its diagnosis.")
        if appointment.status == AppointmentStatus.cancelled:
            raise Conflict("appointment_cancelled", f"Appointment {appointment.appointment_id} was cancelled.")
        modality = Modality(appointment.modality)
        if body.modality is not None and body.modality != modality:
            raise Conflict("modality_mismatch", f"Appointment {appointment.appointment_id} is {modality}, not {body.modality}.")
        if self._diagnoses.exists_for_appointment(appointment.appointment_id):
            raise Conflict("diagnosis_exists", f"Appointment {appointment.appointment_id} already has a diagnosis; edit that one.")
        # Telemedicine rule (remote only): explicit consent, given before the call. Hospital and home
        # visits rely on the hospital's normal consent (FR v4, "Which diagnosis rules apply").
        if modality == Modality.remote and self._consents.active_consent_given_by(
            body.patient_id, ConsentType.diagnosis, appointment.appointment_id, body.diagnosed_at
        ) is None:
            raise Conflict(
                "consent_required",
                "A remote diagnosis needs the patient's active telemedicine consent (consent_type 'diagnosis') for "
                "this appointment, given before the call (RD-006, DM-007).",
            )

        self._patients.mark_identity_verified(body.patient_id)  # RD-004: the method is stored with the diagnosis
        diagnosis_id = self._diagnoses.insert(
            {
                "patient_id": body.patient_id,
                "doctor_id": doctor_id,
                "appointment_id": body.appointment_id,
                "modality": modality.value,
                "diagnosed_at": body.diagnosed_at,
                "symptoms": body.symptoms,
                "icd10_code": body.icd10_code,
                "disease_name": body.disease_name,
                "summary": body.summary,
                "treatment": body.treatment,
                "identity_check_method": body.identity_check_method,
                "is_human_trial": body.is_human_trial,
            }
        )
        if body.medications:
            self._diagnoses.set_medications(diagnosis_id, [m.model_dump() for m in body.medications])
        result = self._read_one(diagnosis_id)
        self._session.commit()
        return result

    def update(self, diagnosis_id: int, body: DiagnosisUpdate, ctx: AuditContext) -> DiagnosisRead:
        doctor_id = require_doctor(ctx)
        set_audit_context(self._session, ctx)
        owner = self._owner(diagnosis_id)
        if owner.doctor_id != doctor_id:
            self._access.deny("edit", [(diagnosis_id, None)], "Only the diagnosing doctor can edit this diagnosis.")
        if owner.signed_at is not None:
            raise Conflict("record_signed", f"Diagnosis {diagnosis_id} is signed and can no longer be edited (DM-005).")
        changes = body.model_dump(exclude_unset=True, exclude={"medications"})
        if "disease_name" in changes and changes["disease_name"] is None:
            raise ApiError(422, "validation_error", "disease_name cannot be removed.")
        if changes:
            self._diagnoses.update_content(diagnosis_id, changes)
        if body.medications is not None:
            self._diagnoses.set_medications(diagnosis_id, [m.model_dump() for m in body.medications])
        result = self._read_one(diagnosis_id)
        self._session.commit()
        return result

    # ---------------------------------------------------------------- status history (RD-005)
    def status_changes(self, diagnosis_id: int, ctx: AuditContext) -> list[StatusChangeRead]:
        set_audit_context(self._session, ctx)
        self._accessible(diagnosis_id, ctx, "view")
        rows = self._diagnoses.status_changes(diagnosis_id)
        self._session.commit()
        return [StatusChangeRead.model_validate(dict(row._mapping)) for row in rows]

    def change_status(self, diagnosis_id: int, body: StatusChangeCreate, ctx: AuditContext) -> StatusChangeRead:
        """The status trigger writes the history row in the same transaction as the update."""
        require_doctor(ctx)
        set_audit_context(self._session, ctx)
        self._accessible(diagnosis_id, ctx, "edit")
        current = self._diagnoses.read(diagnosis_id=diagnosis_id)[0].status
        if current == body.new_status:
            raise Conflict("status_unchanged", f"Diagnosis {diagnosis_id} is already '{current}'.")
        self._diagnoses.set_status(diagnosis_id, body.new_status.value, body.notes)
        latest = self._diagnoses.status_changes(diagnosis_id)[-1]
        self._session.commit()
        return StatusChangeRead.model_validate(dict(latest._mapping))

    # ---------------------------------------------------------------- access log (RD-009)
    def access_logs(self, filters: AccessLogFilter, ctx: AuditContext) -> Page[AccessLogRead]:
        """Custodian and admin: the whole log. Doctors: the log of one record of their own patients."""
        if ctx.principal.role == Role.doctor:
            self._require_doctor_log_scope(filters, ctx)
        rows, total = self._log.search(
            diagnosis_id=filters.diagnosis_id,
            evidence_id=filters.evidence_id,
            user_id=filters.user_id,
            action=filters.action.value if filters.action else None,
            outcome=filters.outcome.value if filters.outcome else None,
            accessed_from=filters.accessed_from,
            accessed_before=filters.accessed_before,
            limit=filters.limit,
            offset=filters.offset,
        )
        items = [
            AccessLogRead(
                log_id=row.log_id,
                user=UserBrief(user_id=row.user_id, username=row.username, role=row.role) if row.user_id else None,
                diagnosis_id=row.diagnosis_id,
                evidence_id=row.evidence_id,
                action=row.action,
                outcome=row.outcome,
                purpose_code=row.purpose_code,
                accessed_at=row.accessed_at,
                ip_address=row.ip_address,
            )
            for row in rows
        ]
        return Page[AccessLogRead](items=items, total=total, limit=filters.limit, offset=filters.offset)

    # ---------------------------------------------------------------- helpers
    def _owner(self, diagnosis_id: int) -> Row:
        owner = self._diagnoses.owner(diagnosis_id)
        if owner is None:
            raise NotFound("Diagnosis", diagnosis_id)
        return owner

    def _accessible(self, diagnosis_id: int, ctx: AuditContext, action: str) -> Row:
        owner = self._owner(diagnosis_id)
        if not self._access.can_access_patient(ctx, owner.patient_id):
            self._access.deny(action, [(diagnosis_id, None)], f"No access to diagnosis {diagnosis_id}.")
        return owner

    def _read_one(self, diagnosis_id: int) -> DiagnosisRead:
        row = self._diagnoses.read(diagnosis_id=diagnosis_id)[0]
        links = self._appointments.video_links([row.appointment_id] if row.appointment_id else [])
        return DiagnosisRead(**diagnosis_fields(row, links))

    def _require_doctor_log_scope(self, filters: AccessLogFilter, ctx: AuditContext) -> None:
        patients: list[int | None] = []
        if filters.diagnosis_id is not None:
            owner = self._diagnoses.owner(filters.diagnosis_id)
            patients.append(owner.patient_id if owner else None)
        if filters.evidence_id is not None:
            owner = self._evidence.owner(filters.evidence_id)
            patients.append(owner.patient_id if owner else None)
        if not patients or not all(
            patient_id is not None and self._access.can_access_patient(ctx, patient_id) for patient_id in patients
        ):
            raise Forbidden(
                "Doctors can query the access log only for a diagnosis or evidence file of their own patients "
                "(filter by diagnosis_id or evidence_id)."
            )
