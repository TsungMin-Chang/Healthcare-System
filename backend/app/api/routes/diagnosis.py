"""Diagnosis records controller (RD-001 ... RD-009): diagnoses of hospital, home and remote visits,
evidence files, consent, access log.

Clinical reads go through logged database read functions (RD-009); every view, edit,
upload and download writes an `access_log` row, including denied attempts.
"""

from collections.abc import Iterator
from typing import Annotated, BinaryIO

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, D, P, R, allow
from app.core.audit import AuditContext, get_audit_context
from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.errors import problem_responses
from app.schemas.common import Page, PathId
from app.schemas.diagnosis import (
    AccessLogFilter,
    AccessLogRead,
    ConsentCreate,
    ConsentRead,
    ConsentStatus,
    ConsentStatusQuery,
    DiagnosisCreate,
    DiagnosisRead,
    DiagnosisTimeline,
    DiagnosisTimelineQuery,
    DiagnosisUpdate,
    EvidenceFileRead,
    EvidenceFileUpdate,
    EvidenceFileWithViewers,
    StatusChangeCreate,
    StatusChangeRead,
)
from app.schemas.enums import EvidenceFileType
from app.services.consent_service import ConsentService
from app.services.diagnosis_service import DiagnosisService
from app.services.evidence_service import EvidenceService

router = APIRouter(tags=["Diagnosis records"], responses=PROTECTED_RESPONSES)

EvidenceUpload = Annotated[UploadFile, File(description="Image (JPEG, PNG, WebP) or video (MP4, MOV, WebM).")]
EvidenceType = Annotated[EvidenceFileType, Form()]
CapturedAt = Annotated[AwareDatetime, Form(description="When the image/video was captured (ISO 8601 with offset).")]
UPLOAD_ERRORS = problem_responses(404, 409, 413, 503)

BINARY_CONTENT = {
    200: {
        "description": "The decrypted file, streamed after its SHA-256 was re-verified.",
        "content": {
            "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
            "image/*": {"schema": {"type": "string", "format": "binary"}},
            "video/*": {"schema": {"type": "string", "format": "binary"}},
        },
    }
}


def get_diagnosis_service(session: Annotated[Session, Depends(get_db_session)]) -> DiagnosisService:
    return DiagnosisService(session)


def get_evidence_service(
    session: Annotated[Session, Depends(get_db_session)], settings: Annotated[Settings, Depends(get_settings)]
) -> EvidenceService:
    return EvidenceService(session, settings)


def get_consent_service(session: Annotated[Session, Depends(get_db_session)]) -> ConsentService:
    return ConsentService(session)


Ctx = Annotated[AuditContext, Depends(get_audit_context)]
Diagnoses = Annotated[DiagnosisService, Depends(get_diagnosis_service)]
Evidence = Annotated[EvidenceService, Depends(get_evidence_service)]
Consents = Annotated[ConsentService, Depends(get_consent_service)]


# ---------------------------------------------------------------- diagnoses
@router.get("/patients/{patient_id}/diagnoses", dependencies=[allow(D, P)], responses=NOT_FOUND)
def get_patient_diagnoses(
    patient_id: PathId, query: Annotated[DiagnosisTimelineQuery, Query()], service: Diagnoses, ctx: Ctx
) -> DiagnosisTimeline:
    """A patient's diagnoses in time order with doctor, treatment, medication, evidence and viewers. (RD-001, RD-007, RD-009, SY-002)

    All three services, or one with `modality` (`Hospital`, `Offline` = home care visit, `Remote`); `Remote` is the
    course spec query "all remote diagnoses in time order". Remote diagnoses carry their
    appointment's `video_link`. Reads through the logged `SECURITY DEFINER` function so each
    record read is logged.
    Doctors see patients they have appointments with; patients see only their own (RD-007).
    A refused request is logged as a denied view of each of the patient's diagnoses.
    """
    return service.timeline(patient_id, query, ctx)


@router.post("/diagnoses", status_code=status.HTTP_201_CREATED, dependencies=[allow(D)], responses=NOT_FOUND_OR_CONFLICT)
def create_diagnosis(body: DiagnosisCreate, service: Diagnoses, ctx: Ctx) -> DiagnosisRead:
    """Record the diagnosis of a hospital, home visit or remote appointment. (RD-002, RD-004, DM-001, DM-007)

    The service comes from the appointment (`modality` may be left out; a different one is
    409 `modality_mismatch`). Every diagnosis needs an identity check method (RD-004): in person
    for hospital and home visits, an ID document on the video call for remote ones. A remote
    diagnosis also needs the patient's telemedicine consent (`consent_type` `diagnosis`) given
    before the call and still active (409 `consent_required`); hospital and home visits rely on
    the hospital's normal consent. The doctor comes from the token and must be the
    appointment's doctor. One diagnosis per appointment (409 `diagnosis_exists`); the
    appointment must be for this patient (409 `appointment_mismatch`) and not cancelled.
    `retention_until` is set by the database trigger (DM-001). The record starts unsigned (DM-005).
    """
    return service.create(body, ctx)


@router.get("/diagnoses/{diagnosis_id}", dependencies=[allow(D, P)], responses=NOT_FOUND)
def get_diagnosis(diagnosis_id: PathId, service: Diagnoses, ctx: Ctx) -> DiagnosisRead:
    """Get one diagnosis (logged read). (RD-001, RD-007, RD-009)"""
    return service.get(diagnosis_id, ctx)


@router.patch("/diagnoses/{diagnosis_id}", dependencies=[allow(D)], responses=NOT_FOUND_OR_CONFLICT)
def update_diagnosis(diagnosis_id: PathId, body: DiagnosisUpdate, service: Diagnoses, ctx: Ctx) -> DiagnosisRead:
    """Edit an unsigned diagnosis; signed records return 409 `record_signed`. (RD-002, DM-005, RD-009)

    Only the diagnosing doctor may edit. `medications`, when given, replaces the whole list.
    The database logs the edit.
    """
    return service.update(diagnosis_id, body, ctx)


@router.get("/diagnoses/{diagnosis_id}/status-changes", dependencies=[allow(D, P)], responses=NOT_FOUND)
def list_status_changes(diagnosis_id: PathId, service: Diagnoses, ctx: Ctx) -> list[StatusChangeRead]:
    """History of status changes of a diagnosis. (RD-005)"""
    return service.status_changes(diagnosis_id, ctx)


@router.post(
    "/diagnoses/{diagnosis_id}/status-changes",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(D)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def change_diagnosis_status(
    diagnosis_id: PathId, body: StatusChangeCreate, service: Diagnoses, ctx: Ctx
) -> StatusChangeRead:
    """Change a diagnosis status (current -> past), keeping the history row in the same transaction. (RD-005)

    The database trigger writes the history row with the doctor and the notes. Setting the
    status it already has returns 409 `status_unchanged`.
    """
    return service.change_status(diagnosis_id, body, ctx)


# ---------------------------------------------------------------- evidence files
@router.get("/diagnoses/{diagnosis_id}/evidence-files", dependencies=[allow(D, P)], responses=NOT_FOUND)
def list_diagnosis_evidence(diagnosis_id: PathId, service: Evidence, ctx: Ctx) -> list[EvidenceFileWithViewers]:
    """Evidence files of a diagnosis with who viewed or downloaded each, and when. (RD-001, RD-003)"""
    return service.list_for_diagnosis(diagnosis_id, ctx)


@router.post(
    "/diagnoses/{diagnosis_id}/evidence-files",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(D)],
    responses=UPLOAD_ERRORS,
)
def upload_diagnosis_evidence(
    diagnosis_id: PathId,
    file: EvidenceUpload,
    file_type: EvidenceType,
    captured_at: CapturedAt,
    service: Evidence,
    ctx: Ctx,
) -> EvidenceFileRead:
    """Upload an image or video and link it to the diagnosis. (RD-003, DM-007, DM-010, DM-011, RD-009)

    Checks type, content and size (413 above `EVIDENCE_MAX_BYTES`), requires recording consent
    (DM-007), hashes with SHA-256 (DM-010), encrypts at rest outside the database (DM-011) and
    logs the upload. Signed diagnoses take no new files (409 `record_signed`).
    """
    return service.upload_for_diagnosis(diagnosis_id, file, file_type, captured_at, ctx)


@router.get("/appointments/{appointment_id}/evidence-files", dependencies=[allow(D, P)], responses=NOT_FOUND)
def list_appointment_evidence(appointment_id: PathId, service: Evidence, ctx: Ctx) -> list[EvidenceFileRead]:
    """Files the patient uploaded for an appointment, before or during the diagnosis. (RD-008)"""
    return service.list_for_appointment(appointment_id, ctx)


@router.post(
    "/appointments/{appointment_id}/evidence-files",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(P)],
    responses=UPLOAD_ERRORS,
)
def upload_appointment_evidence(
    appointment_id: PathId,
    file: EvidenceUpload,
    file_type: EvidenceType,
    captured_at: CapturedAt,
    service: Evidence,
    ctx: Ctx,
) -> EvidenceFileRead:
    """Patient uploads symptom images/videos for an upcoming or current remote appointment. (RD-008, DM-007, DM-010, DM-011)

    Only for the patient's own remote appointments that are requested or confirmed and not
    over (409 `not_remote` / `appointment_closed`); needs recording consent (DM-007).
    """
    return service.upload_for_appointment(appointment_id, file, file_type, captured_at, ctx)


@router.get("/evidence-files/{evidence_id}", dependencies=[allow(D, P, R)], responses=NOT_FOUND)
def get_evidence_file(evidence_id: PathId, service: Evidence, ctx: Ctx) -> EvidenceFileRead:
    """Evidence file metadata: hash, size, timestamps, integrity and retention. (RD-001, DM-010)"""
    return service.get(evidence_id, ctx)


@router.patch("/evidence-files/{evidence_id}", dependencies=[allow(D)], responses=NOT_FOUND_OR_CONFLICT)
def attach_evidence_file(
    evidence_id: PathId, body: EvidenceFileUpdate, service: Evidence, ctx: Ctx
) -> EvidenceFileRead:
    """Attach a patient-uploaded file to a diagnosis of the same appointment. (RD-008)

    Only the diagnosing doctor; the file must come from the diagnosis's appointment
    (409 `appointment_mismatch`) and not belong to another diagnosis (409 `already_attached`).
    """
    return service.attach(evidence_id, body, ctx)


@router.get(
    "/evidence-files/{evidence_id}/content",
    response_class=Response,
    dependencies=[allow(D, P)],
    responses={**BINARY_CONTENT, **problem_responses(404, 409, 503)},
)
def download_evidence_file(evidence_id: PathId, service: Evidence, ctx: Ctx) -> Response:
    """Download (decrypt and stream) an evidence file after re-verifying its hash. (RD-009, DM-010, DM-011, SY-003)

    A hash mismatch marks the file `mismatch` and returns 409 `integrity_mismatch`; a missing
    file is marked `missing` (409 `file_missing`). Every attempt, allowed or denied, is logged.
    Files are never served from a public URL.
    """
    downloaded = service.download(evidence_id, ctx)
    return StreamingResponse(
        _stream(downloaded.stream),
        media_type=downloaded.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{downloaded.filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Evidence-SHA256": downloaded.sha256,
        },
    )


def _stream(file: BinaryIO, chunk_bytes: int = 64 * 1024) -> Iterator[bytes]:
    try:
        while chunk := file.read(chunk_bytes):
            yield chunk
    finally:
        file.close()


# ---------------------------------------------------------------- consent
@router.get("/patients/{patient_id}/consents", dependencies=[allow(P, D, A)], responses=NOT_FOUND)
def list_consents(patient_id: PathId, service: Consents, ctx: Ctx) -> list[ConsentRead]:
    """All consents of a patient, including withdrawn ones. (RD-006)"""
    return service.list(patient_id, ctx)


@router.post(
    "/patients/{patient_id}/consents", status_code=status.HTTP_201_CREATED, dependencies=[allow(P, A)], responses=NOT_FOUND
)
def give_consent(patient_id: PathId, body: ConsentCreate, service: Consents, ctx: Ctx) -> ConsentRead:
    """Record consent for diagnosis, recording or sharing: who, relationship, method, purpose. (RD-006, DM-006)

    `proof` holds the signature or the acknowledged text; it is stored but never returned.
    `given_at` is the database time.
    """
    return service.give(patient_id, body, ctx)


@router.post(
    "/patients/{patient_id}/consents/{consent_id}/withdrawal", dependencies=[allow(P, A)], responses=NOT_FOUND_OR_CONFLICT
)
def withdraw_consent(patient_id: PathId, consent_id: PathId, service: Consents, ctx: Ctx) -> ConsentRead:
    """Withdraw a consent. Stops future recording/sharing; retained records are kept (DM-001). (RD-006)"""
    return service.withdraw(patient_id, consent_id, ctx)


@router.get("/patients/{patient_id}/consent-status", dependencies=[allow(P, D, A)], responses=NOT_FOUND)
def check_consent(
    patient_id: PathId, query: Annotated[ConsentStatusQuery, Query()], service: Consents, ctx: Ctx
) -> ConsentStatus:
    """Whether an active consent covers a scope, so the UI can enable recording/upload buttons. (DM-007)"""
    return service.status(patient_id, query, ctx)


# ---------------------------------------------------------------- access log
@router.get("/access-logs", dependencies=[allow(D, R, A)])
def list_access_logs(filters: Annotated[AccessLogFilter, Query()], service: Diagnoses, ctx: Ctx) -> Page[AccessLogRead]:
    """Query the append-only access log by record, user, action, outcome and time. (RD-009)

    Custodians and administrators see the whole log; doctors only the log of a diagnosis or
    evidence file of their own patients (filter by `diagnosis_id` or `evidence_id`).
    """
    return service.access_logs(filters, ctx)
