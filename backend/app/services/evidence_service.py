"""Evidence files: upload, attach, list, download (RD-001, RD-003, RD-008, RD-009, DM-007, DM-010, DM-011).

Files are checked (type, content, size), hashed with SHA-256 and encrypted outside the database
(`app.core.storage`). The database logs every upload, view and download; this layer decides who
may do what and requires a recording consent before anything is stored (DM-007).
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import BinaryIO

from fastapi import UploadFile
from sqlalchemy import Row
from sqlalchemy.orm import Session

from app.core.audit import AuditContext
from app.core.config import Settings
from app.core.database import set_audit_context
from app.core.errors import ApiError, Conflict, Forbidden, NotFound
from app.core.storage import EmptyFile, EvidenceStore, FileMissing, FileTooLarge, IntegrityMismatch, StoreNotConfigured
from app.core.timeutils import utc_now
from app.repositories.postgres.access_log_repository import AccessLogRepository
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.consent_repository import ConsentRepository
from app.repositories.postgres.diagnosis_repository import DiagnosisRepository
from app.repositories.postgres.evidence_repository import EvidenceRepository
from app.schemas.briefs import UserBrief
from app.schemas.diagnosis import EvidenceFileRead, EvidenceFileUpdate, EvidenceFileWithViewers, EvidenceViewer
from app.schemas.enums import AppointmentStatus, ConsentType, EvidenceFileType, Modality, Role
from app.services.clinical_access import ClinicalAccess

ALLOWED_TYPES: dict[EvidenceFileType, dict[str, str]] = {  # MIME type -> file extension
    EvidenceFileType.image: {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"},
    EvidenceFileType.video: {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"},
}
CAPTURE_CLOCK_SKEW = timedelta(minutes=5)


@dataclass
class DownloadedFile:
    stream: BinaryIO  # decrypted and verified; the caller closes it
    mime_type: str
    sha256: str
    filename: str


def sniff_types(head: bytes) -> set[str]:
    """MIME types the first bytes of a file are consistent with (magic numbers)."""
    if head.startswith(b"\xff\xd8\xff"):
        return {"image/jpeg"}
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"image/png"}
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return {"image/webp"}
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return {"video/webm"}
    if head[4:8] == b"ftyp":  # ISO base media: MP4 and QuickTime share the container
        return {"video/mp4", "video/quicktime"}
    return set()


def evidence_with_viewers(
    evidence: EvidenceRepository, log: AccessLogRepository, diagnosis_ids: Sequence[int]
) -> dict[int, list[EvidenceFileWithViewers]]:
    """Files of these diagnoses (logged reads), each with who viewed or downloaded it (RD-001)."""
    if not diagnosis_ids:
        return {}
    rows = evidence.read(diagnosis_ids=diagnosis_ids)
    viewers: dict[int, list[EvidenceViewer]] = defaultdict(list)
    for row in log.viewers([r.evidence_id for r in rows]):
        viewers[row.evidence_id].append(
            EvidenceViewer(
                user=UserBrief(user_id=row.user_id, username=row.username, role=row.role),
                action=row.action,
                accessed_at=row.accessed_at,
            )
        )
    files: dict[int, list[EvidenceFileWithViewers]] = defaultdict(list)
    for row in rows:
        files[row.diagnosis_id].append(
            EvidenceFileWithViewers(**dict(row._mapping), viewers=viewers.get(row.evidence_id, []))
        )
    return files


class EvidenceService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._store = EvidenceStore.from_settings(settings)
        self._evidence = EvidenceRepository(session)
        self._diagnoses = DiagnosisRepository(session)
        self._appointments = AppointmentRepository(session)
        self._consents = ConsentRepository(session)
        self._log = AccessLogRepository(session)
        self._access = ClinicalAccess(session)

    # ---------------------------------------------------------------- doctor: files of a diagnosis (RD-003)
    def list_for_diagnosis(self, diagnosis_id: int, ctx: AuditContext) -> list[EvidenceFileWithViewers]:
        set_audit_context(self._session, ctx)
        owner = self._diagnosis(diagnosis_id)
        if not self._access.can_access_patient(ctx, owner.patient_id):
            self._access.deny("view", [(diagnosis_id, None)], f"No access to diagnosis {diagnosis_id}.")
        files = evidence_with_viewers(self._evidence, self._log, [diagnosis_id]).get(diagnosis_id, [])
        self._session.commit()
        return files

    def upload_for_diagnosis(
        self, diagnosis_id: int, upload: UploadFile, file_type: EvidenceFileType, captured_at: datetime, ctx: AuditContext
    ) -> EvidenceFileRead:
        set_audit_context(self._session, ctx)
        owner = self._diagnosis(diagnosis_id)
        if not self._access.can_access_patient(ctx, owner.patient_id):
            self._access.deny("upload", [(diagnosis_id, None)], f"No access to diagnosis {diagnosis_id}.")
        if owner.signed_at is not None:
            raise Conflict("record_signed", f"Diagnosis {diagnosis_id} is signed; no files can be added (DM-005).")
        self._require_recording_consent(owner.patient_id, owner.appointment_id)
        mime_type = self._check_upload(upload, file_type, captured_at)
        return self._store_and_record(upload, file_type, mime_type, captured_at, ctx, diagnosis_id=diagnosis_id)

    # ---------------------------------------------------------------- patient: files for an appointment (RD-008)
    def list_for_appointment(self, appointment_id: int, ctx: AuditContext) -> list[EvidenceFileRead]:
        set_audit_context(self._session, ctx)
        appointment = self._appointment(appointment_id)
        if not self._access.can_access_patient(ctx, appointment.patient_id):
            raise Forbidden(f"No access to appointment {appointment_id}.")
        rows = self._evidence.read(appointment_id=appointment_id)
        self._session.commit()
        return [EvidenceFileRead.model_validate(dict(row._mapping)) for row in rows]

    def upload_for_appointment(
        self, appointment_id: int, upload: UploadFile, file_type: EvidenceFileType, captured_at: datetime, ctx: AuditContext
    ) -> EvidenceFileRead:
        set_audit_context(self._session, ctx)
        appointment = self._appointment(appointment_id)
        if ctx.principal.patient_id != appointment.patient_id:
            raise Forbidden("Patients can upload files only for their own appointments.")
        if appointment.modality != Modality.remote:
            raise Conflict("not_remote", f"Appointment {appointment_id} is not a remote appointment.")
        if appointment.status not in (AppointmentStatus.requested, AppointmentStatus.confirmed) or not appointment.not_ended:
            raise Conflict("appointment_closed", "Files are accepted only for upcoming or current appointments.")
        self._require_recording_consent(appointment.patient_id, appointment_id)
        mime_type = self._check_upload(upload, file_type, captured_at)
        return self._store_and_record(upload, file_type, mime_type, captured_at, ctx, appointment_id=appointment_id)

    # ---------------------------------------------------------------- one file
    def get(self, evidence_id: int, ctx: AuditContext) -> EvidenceFileRead:
        set_audit_context(self._session, ctx)
        owner = self._file(evidence_id)
        if not self._access.can_access_patient(ctx, owner.patient_id, also=(Role.custodian,)):
            self._access.deny("view", [(owner.diagnosis_id, evidence_id)], f"No access to evidence file {evidence_id}.")
        row = self._evidence.read(evidence_id=evidence_id)[0]
        self._session.commit()
        return EvidenceFileRead.model_validate(dict(row._mapping))

    def attach(self, evidence_id: int, body: EvidenceFileUpdate, ctx: AuditContext) -> EvidenceFileRead:
        """RD-008: the diagnosing doctor attaches a patient upload of the same appointment."""
        set_audit_context(self._session, ctx)
        file = self._file(evidence_id)
        diagnosis = self._diagnosis(body.diagnosis_id)
        if ctx.principal.doctor_id is None or diagnosis.doctor_id != ctx.principal.doctor_id:
            self._access.deny(
                "edit", [(diagnosis.diagnosis_id, evidence_id)], "Only the diagnosing doctor can attach files to it."
            )
        if file.deleted:
            raise Conflict("file_deleted", f"Evidence file {evidence_id} was deleted.")
        if file.diagnosis_id is not None and file.diagnosis_id != diagnosis.diagnosis_id:
            raise Conflict("already_attached", f"Evidence file {evidence_id} belongs to diagnosis {file.diagnosis_id}.")
        if file.diagnosis_id is None:
            if file.appointment_id is None or file.appointment_id != diagnosis.appointment_id:
                raise Conflict("appointment_mismatch", "The file was uploaded for a different appointment.")
            if diagnosis.signed_at is not None:
                raise Conflict("record_signed", f"Diagnosis {diagnosis.diagnosis_id} is signed (DM-005).")
            self._evidence.attach(evidence_id, diagnosis.diagnosis_id)
        row = self._evidence.read(evidence_id=evidence_id)[0]
        self._session.commit()
        return EvidenceFileRead.model_validate(dict(row._mapping))

    def download(self, evidence_id: int, ctx: AuditContext) -> DownloadedFile:
        """Decrypt and re-verify the hash (DM-010) before serving; every attempt is logged (RD-009)."""
        set_audit_context(self._session, ctx)
        owner = self._file(evidence_id)
        if not self._access.can_access_patient(ctx, owner.patient_id):
            self._access.deny("download", [(owner.diagnosis_id, evidence_id)], f"No access to evidence file {evidence_id}.")
        opened = self._evidence.open(evidence_id) if not owner.deleted else None
        if opened is None:
            raise Conflict("file_deleted", f"Evidence file {evidence_id} was deleted.")
        try:
            stream = self._store.open_verified(opened.storage_uri, opened.sha256, opened.encryption_key_id)
        except FileMissing:
            self._fail_integrity(evidence_id, "missing")
            raise Conflict("file_missing", f"The stored file of evidence {evidence_id} is missing (DM-010).") from None
        except IntegrityMismatch:
            self._fail_integrity(evidence_id, "mismatch")
            raise Conflict(
                "integrity_mismatch", f"Evidence file {evidence_id} no longer matches its recorded SHA-256 (DM-010)."
            ) from None
        except StoreNotConfigured as exc:
            raise ApiError(503, "storage_not_configured", str(exc)) from None
        self._evidence.set_integrity(evidence_id, "ok")
        self._session.commit()
        mime_type = opened.mime_type or "application/octet-stream"
        extension = ALLOWED_TYPES[EvidenceFileType(opened.file_type)].get(mime_type, "")
        return DownloadedFile(stream, mime_type, opened.sha256, f"evidence-{evidence_id}{extension}")

    # ---------------------------------------------------------------- helpers
    def _diagnosis(self, diagnosis_id: int) -> Row:
        owner = self._diagnoses.owner(diagnosis_id)
        if owner is None:
            raise NotFound("Diagnosis", diagnosis_id)
        return owner

    def _appointment(self, appointment_id: int) -> Row:
        appointment = self._appointments.get(appointment_id)
        if appointment is None:
            raise NotFound("Appointment", appointment_id)
        return appointment

    def _file(self, evidence_id: int) -> Row:
        owner = self._evidence.owner(evidence_id)
        if owner is None:
            raise NotFound("Evidence file", evidence_id)
        return owner

    def _require_recording_consent(self, patient_id: int, appointment_id: int | None) -> None:
        if self._consents.active_consent(patient_id, ConsentType.recording, appointment_id) is None:
            raise Conflict("consent_required", "The patient has no active consent to recording (DM-007).")

    def _check_upload(self, upload: UploadFile, file_type: EvidenceFileType, captured_at: datetime) -> str:
        allowed = ALLOWED_TYPES[file_type]
        mime_type = (upload.content_type or "").split(";")[0].strip().lower()
        if mime_type not in allowed:
            raise ApiError(
                422,
                "unsupported_file_type",
                f"An {file_type.value} must be one of {', '.join(allowed)}; got '{mime_type or 'none'}'.",
            )
        head = upload.file.read(16)
        upload.file.seek(0)
        if mime_type not in sniff_types(head):
            raise ApiError(422, "file_type_mismatch", f"The file content is not {mime_type}.")
        if captured_at > utc_now() + CAPTURE_CLOCK_SKEW:
            raise ApiError(422, "captured_in_future", "captured_at is in the future.")
        return mime_type

    def _store_and_record(
        self,
        upload: UploadFile,
        file_type: EvidenceFileType,
        mime_type: str,
        captured_at: datetime,
        ctx: AuditContext,
        *,
        diagnosis_id: int | None = None,
        appointment_id: int | None = None,
    ) -> EvidenceFileRead:
        try:
            stored = self._store.put(upload.file, self._settings.evidence_max_bytes)
        except FileTooLarge:
            raise ApiError(413, "file_too_large", f"Files may be at most {self._settings.evidence_max_bytes} bytes.") from None
        except EmptyFile:
            raise ApiError(422, "empty_file", "The file is empty.") from None
        except StoreNotConfigured as exc:
            raise ApiError(503, "storage_not_configured", str(exc)) from None
        try:
            evidence_id = self._evidence.insert(
                {
                    "diagnosis_id": diagnosis_id,
                    "appointment_id": appointment_id,
                    "uploaded_by": ctx.user_id,
                    "file_type": file_type.value,
                    "storage_uri": stored.storage_uri,
                    "sha256": stored.sha256,
                    "size_bytes": stored.size_bytes,
                    "mime_type": mime_type,
                    "captured_at": captured_at,
                    "encryption_key_id": stored.encryption_key_id,
                }
            )
            row = self._evidence.read(evidence_id=evidence_id)[0]
            self._session.commit()
        except BaseException:
            self._session.rollback()
            self._store.delete(stored.storage_uri)
            raise
        return EvidenceFileRead.model_validate(dict(row._mapping))

    def _fail_integrity(self, evidence_id: int, status: str) -> None:
        self._evidence.set_integrity(evidence_id, status)
        self._session.commit()
