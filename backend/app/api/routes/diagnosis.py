"""Remote diagnosis controller (RD-001 ... RD-009): diagnoses, evidence files, consent, access log.

Clinical reads go through logged database read functions (RD-009); every view, edit,
upload and download writes an `access_log` row, including denied attempts.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from pydantic import AwareDatetime

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, D, P, R, allow
from app.api.routes.records import get_records_service
from app.core.errors import NotImplementedYet
from app.core.security import Principal, get_current_principal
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
from app.services.records_service import RecordsService

router = APIRouter(tags=["Remote diagnosis"], responses=PROTECTED_RESPONSES)

EvidenceUpload = Annotated[UploadFile, File(description="Image or video; type and size are checked.")]
EvidenceType = Annotated[EvidenceFileType, Form()]
CapturedAt = Annotated[AwareDatetime, Form(description="When the image/video was captured (ISO 8601 with offset).")]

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


# ---------------------------------------------------------------- diagnoses
@router.get("/patients/{patient_id}/diagnoses", dependencies=[allow(D, P)], responses=NOT_FOUND)
def get_patient_diagnoses(patient_id: PathId, query: Annotated[DiagnosisTimelineQuery, Query()]) -> DiagnosisTimeline:
    """A patient's diagnoses in time order (remote first) with doctor, treatment, medication, evidence and viewers. (RD-001, RD-007, RD-009, SY-002)

    Reads through the logged `SECURITY DEFINER` function so each record read is logged.
    Doctors see patients they have appointments with; patients see only their own (RD-007).
    """
    raise NotImplementedYet()


@router.post("/diagnoses", status_code=status.HTTP_201_CREATED, dependencies=[allow(D)], responses=NOT_FOUND_OR_CONFLICT)
def create_diagnosis(body: DiagnosisCreate) -> DiagnosisRead:
    """Record a remote diagnosis linked to an appointment. (RD-002, RD-004, DM-001, DM-007)

    Requires an identity check method (RD-004) and an active diagnosis consent (DM-007,
    409 `consent_required` otherwise). The doctor comes from the token. `retention_until`
    is set by the database trigger (DM-001). The record starts unsigned (DM-005).
    """
    raise NotImplementedYet()


@router.get("/diagnoses/{diagnosis_id}", dependencies=[allow(D, P)], responses=NOT_FOUND)
def get_diagnosis(diagnosis_id: PathId) -> DiagnosisRead:
    """Get one diagnosis (logged read). (RD-001, RD-007, RD-009)"""
    raise NotImplementedYet()


@router.patch("/diagnoses/{diagnosis_id}", dependencies=[allow(D)], responses=NOT_FOUND_OR_CONFLICT)
def update_diagnosis(diagnosis_id: PathId, body: DiagnosisUpdate) -> DiagnosisRead:
    """Edit an unsigned diagnosis; signed records return 409 `record_signed`. (RD-002, DM-005, RD-009)"""
    raise NotImplementedYet()


@router.get("/diagnoses/{diagnosis_id}/status-changes", dependencies=[allow(D, P)], responses=NOT_FOUND)
def list_status_changes(diagnosis_id: PathId) -> list[StatusChangeRead]:
    """History of status changes of a diagnosis. (RD-005)"""
    raise NotImplementedYet()


@router.post(
    "/diagnoses/{diagnosis_id}/status-changes",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(D)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def change_diagnosis_status(diagnosis_id: PathId, body: StatusChangeCreate) -> StatusChangeRead:
    """Change a diagnosis status (current -> past), keeping the history row in the same transaction. (RD-005)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- evidence files
@router.get("/diagnoses/{diagnosis_id}/evidence-files", dependencies=[allow(D, P)], responses=NOT_FOUND)
def list_diagnosis_evidence(diagnosis_id: PathId) -> list[EvidenceFileWithViewers]:
    """Evidence files of a diagnosis with who viewed or downloaded each, and when. (RD-001, RD-003)"""
    raise NotImplementedYet()


@router.post(
    "/diagnoses/{diagnosis_id}/evidence-files",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(D)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def upload_diagnosis_evidence(
    diagnosis_id: PathId, file: EvidenceUpload, file_type: EvidenceType, captured_at: CapturedAt
) -> EvidenceFileRead:
    """Upload an image or video and link it to the diagnosis. (RD-003, DM-007, DM-010, DM-011, RD-009)

    Checks type and size, requires recording consent (DM-007), hashes with SHA-256
    (DM-010), encrypts at rest outside the database (DM-011) and logs the upload.
    """
    raise NotImplementedYet()


@router.get("/appointments/{appointment_id}/evidence-files", dependencies=[allow(D, P)], responses=NOT_FOUND)
def list_appointment_evidence(appointment_id: PathId) -> list[EvidenceFileRead]:
    """Files the patient uploaded for an appointment, before or during the diagnosis. (RD-008)"""
    raise NotImplementedYet()


@router.post(
    "/appointments/{appointment_id}/evidence-files",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(P)],
    responses=NOT_FOUND_OR_CONFLICT,
)
def upload_appointment_evidence(
    appointment_id: PathId, file: EvidenceUpload, file_type: EvidenceType, captured_at: CapturedAt
) -> EvidenceFileRead:
    """Patient uploads symptom images/videos for an upcoming or current remote appointment. (RD-008, DM-007, DM-010, DM-011)"""
    raise NotImplementedYet()


@router.get("/evidence-files/{evidence_id}", dependencies=[allow(D, P, R)], responses=NOT_FOUND)
def get_evidence_file(evidence_id: PathId) -> EvidenceFileRead:
    """Evidence file metadata: hash, size, timestamps, integrity and retention. (RD-001, DM-010)"""
    raise NotImplementedYet()


@router.patch("/evidence-files/{evidence_id}", dependencies=[allow(D)], responses=NOT_FOUND_OR_CONFLICT)
def attach_evidence_file(evidence_id: PathId, body: EvidenceFileUpdate) -> EvidenceFileRead:
    """Attach a patient-uploaded file to a diagnosis of the same appointment. (RD-008)"""
    raise NotImplementedYet()


@router.get(
    "/evidence-files/{evidence_id}/content",
    response_class=Response,
    dependencies=[allow(D, P)],
    responses={**BINARY_CONTENT, **NOT_FOUND_OR_CONFLICT},
)
def download_evidence_file(evidence_id: PathId) -> Response:
    """Download (decrypt and stream) an evidence file after re-verifying its hash. (RD-009, DM-010, DM-011, SY-003)

    A hash mismatch marks the file `mismatch` and returns 409 `integrity_mismatch`. Every
    attempt, allowed or denied, is logged. Files are never served from a public URL.
    """
    raise NotImplementedYet()


# ---------------------------------------------------------------- consent
@router.get("/patients/{patient_id}/consents", dependencies=[allow(P, D, A)], responses=NOT_FOUND)
def list_consents(patient_id: PathId) -> list[ConsentRead]:
    """All consents of a patient, including withdrawn ones. (RD-006)"""
    raise NotImplementedYet()


@router.post(
    "/patients/{patient_id}/consents", status_code=status.HTTP_201_CREATED, dependencies=[allow(P, A)], responses=NOT_FOUND
)
def give_consent(patient_id: PathId, body: ConsentCreate) -> ConsentRead:
    """Record consent for diagnosis, recording or sharing: who, relationship, method, purpose. (RD-006, DM-006)"""
    raise NotImplementedYet()


@router.post(
    "/patients/{patient_id}/consents/{consent_id}/withdrawal", dependencies=[allow(P, A)], responses=NOT_FOUND_OR_CONFLICT
)
def withdraw_consent(patient_id: PathId, consent_id: PathId) -> ConsentRead:
    """Withdraw a consent. Stops future recording/sharing; retained records are kept (DM-001). (RD-006)"""
    raise NotImplementedYet()


@router.get("/patients/{patient_id}/consent-status", dependencies=[allow(P, D, A)], responses=NOT_FOUND)
def check_consent(
    patient_id: PathId,
    query: Annotated[ConsentStatusQuery, Query()],
    principal: Annotated[Principal, Depends(get_current_principal)],
    service: Annotated[RecordsService, Depends(get_records_service)]
) -> ConsentStatus:
    """Whether an active consent covers a scope, so the UI can enable recording/upload buttons. (DM-007)"""
    return service.consent_status(patient_id, query, principal)


# ---------------------------------------------------------------- access log
@router.get("/access-logs", dependencies=[allow(D, R, A)])
def list_access_logs(filters: Annotated[AccessLogFilter, Query()]) -> Page[AccessLogRead]:
    """Query the append-only access log by record, user, action, outcome and time. (RD-009)"""
    raise NotImplementedYet()
