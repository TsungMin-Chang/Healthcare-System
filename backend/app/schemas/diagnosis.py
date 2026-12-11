"""Diagnosis records (RD-001 ... RD-009): diagnoses of all three services, evidence files, consent, access log."""

from datetime import date
from ipaddress import IPv4Address, IPv6Address

from pydantic import AwareDatetime, Field

from app.schemas.briefs import DoctorBrief, UserBrief
from app.schemas.common import ApiModel, ApiRequest, Icd10Code, Id, PageQuery, QueryModel
from app.schemas.enums import (
    AccessAction,
    AccessOutcome,
    ConsentMethod,
    ConsentRelationship,
    ConsentType,
    DiagnosisStatus,
    EvidenceFileType,
    IntegrityStatus,
    Modality,
    SignatureType,
)


# ---------------------------------------------------------------- diagnoses
class MedicationIn(ApiRequest):
    drug_name: str = Field(min_length=1, max_length=200)
    dose: str | None = Field(default=None, max_length=100)
    frequency: str | None = Field(default=None, max_length=100)
    duration_days: int | None = Field(default=None, ge=1, le=3650)


class MedicationRead(ApiModel):
    medication_id: int
    drug_name: str
    dose: str | None = None
    frequency: str | None = None
    duration_days: int | None = None


class DiagnosisCreate(ApiRequest):
    """The diagnosing doctor is the authenticated user (RD-004), never a body field."""

    patient_id: Id
    appointment_id: Id = Field(description="RD-002: the appointment (hospital, home visit or remote) this diagnosis records.")
    modality: Modality | None = Field(
        default=None, description="The service. Defaults to the appointment's; if given, it must match (409 `modality_mismatch`)."
    )
    diagnosed_at: AwareDatetime | None = Field(default=None, description="Defaults to the database time.")
    identity_check_method: str = Field(
        min_length=3,
        max_length=200,
        description="RD-004: how the patient's identity was checked. Hospital and home visits: in person, e.g. the NHI "
        "card. Remote: an ID document shown on the video call.",
        examples=["NHI card checked in person", "ID document shown on the video call"],
    )
    symptoms: str | None = Field(default=None, max_length=4000)
    icd10_code: Icd10Code | None = None
    disease_name: str = Field(min_length=1, max_length=300)
    summary: str | None = Field(default=None, max_length=8000)
    treatment: str | None = Field(default=None, max_length=8000)
    medications: list[MedicationIn] = Field(default_factory=list)
    is_human_trial: bool = Field(default=False, description="DM-001: trial records have no retention end date.")
    purpose_code: str = Field(default="clinical_record", description="DM-006 processing purpose.")


class DiagnosisUpdate(ApiRequest):
    """Allowed only while the record is unsigned (DM-005). Status changes use RD-005."""

    symptoms: str | None = Field(default=None, max_length=4000)
    icd10_code: Icd10Code | None = None
    disease_name: str | None = Field(default=None, min_length=1, max_length=300)
    summary: str | None = Field(default=None, max_length=8000)
    treatment: str | None = Field(default=None, max_length=8000)
    medications: list[MedicationIn] | None = Field(default=None, description="Replaces the whole list when given.")


class DiagnosisRead(ApiModel):
    diagnosis_id: int
    patient_id: int
    doctor: DoctorBrief
    appointment_id: int | None = None
    modality: Modality
    video_link: str | None = Field(
        default=None, description="RD-002: the appointment's video-call link from the hospital system (remote only)."
    )
    diagnosed_at: AwareDatetime
    identity_check_method: str
    symptoms: str | None = None
    icd10_code: str | None = None
    disease_name: str
    summary: str | None = None
    treatment: str | None = None
    medications: list[MedicationRead] = Field(default_factory=list)
    status: DiagnosisStatus
    is_signed: bool
    signature_type: SignatureType | None = None
    signed_at: AwareDatetime | None = None
    is_human_trial: bool
    retention_until: date | None = Field(default=None, description="Null for human-trial records (DM-001).")
    created_at: AwareDatetime
    updated_at: AwareDatetime


class DiagnosisTimelineQuery(QueryModel):
    modality: Modality | None = Field(
        default=None,
        description="RD-001: only one service. `Remote` gives the course spec query: all remote diagnoses in time order.",
    )
    status: DiagnosisStatus | None = None


# ---------------------------------------------------------------- evidence files (RD-003, RD-008, DM-010, DM-011)
class EvidenceFileRead(ApiModel):
    """Metadata only. The storage path and encryption key id are never exposed (DM-011)."""

    evidence_id: int
    diagnosis_id: int | None = None
    appointment_id: int | None = None
    uploaded_by: int
    file_type: EvidenceFileType
    mime_type: str | None = None
    size_bytes: int
    sha256: str
    captured_at: AwareDatetime
    stored_at: AwareDatetime
    integrity_status: IntegrityStatus
    last_verified_at: AwareDatetime | None = None
    retention_until: date | None = None
    deleted: bool = False


class EvidenceViewer(ApiModel):
    user: UserBrief
    action: AccessAction
    accessed_at: AwareDatetime


class EvidenceFileWithViewers(EvidenceFileRead):
    viewers: list[EvidenceViewer] = Field(description="RD-001: who viewed or downloaded the file, and when.")


class EvidenceFileUpdate(ApiRequest):
    """RD-008: the doctor attaches a patient upload to the diagnosis."""

    diagnosis_id: Id


class DiagnosisTimelineEntry(DiagnosisRead):
    evidence_files: list[EvidenceFileWithViewers]


class DiagnosisTimeline(ApiModel):
    patient_id: int
    diagnoses: list[DiagnosisTimelineEntry] = Field(description="In time order (diagnosed_at).")


# ---------------------------------------------------------------- status history (RD-005)
class StatusChangeCreate(ApiRequest):
    new_status: DiagnosisStatus
    notes: str | None = Field(default=None, max_length=2000)


class StatusChangeRead(ApiModel):
    update_id: int
    diagnosis_id: int
    updated_by: int
    changed_at: AwareDatetime
    previous_status: DiagnosisStatus | None = None
    new_status: DiagnosisStatus | None = None
    notes: str | None = None


# ---------------------------------------------------------------- consent (RD-006, DM-007)
class ConsentCreate(ApiRequest):
    """`given_at` is the database time when the consent is recorded (SY-004)."""

    consent_type: ConsentType = Field(
        description="`diagnosis`: the explicit telemedicine consent a remote diagnosis needs before the call (hospital "
        "and home visits rely on the hospital's normal consent). `recording`: images or video. `sharing`: data sharing."
    )
    purpose_code: str = Field(description="DM-006 processing purpose, e.g. `telemedicine`.")
    appointment_id: Id | None = Field(default=None, description="Omit for a standing consent.")
    given_by_name: str = Field(min_length=1, max_length=200)
    relationship: ConsentRelationship
    method: ConsentMethod
    proof: str = Field(
        min_length=1,
        max_length=500_000,
        description="RD-006: the e-signature (e.g. a data URL of the drawn signature), the exact text the person "
        "ticked (checkbox), or a reference to the recording or scan. Stored, never returned.",
        examples=["I agree to remote diagnosis by video for this appointment."],
    )


class ConsentRead(ApiModel):
    consent_id: int
    patient_id: int
    appointment_id: int | None = None
    consent_type: ConsentType
    purpose_code: str
    given_by_name: str
    relationship: ConsentRelationship
    method: ConsentMethod
    given_at: AwareDatetime
    withdrawn_at: AwareDatetime | None = None
    is_active: bool


class ConsentStatusQuery(QueryModel):
    consent_type: ConsentType
    appointment_id: Id | None = None


class ConsentStatus(ApiModel):
    patient_id: int
    consent_type: ConsentType
    appointment_id: int | None = None
    active: bool
    consent_id: int | None = Field(default=None, description="The consent that grants it, if any.")
    checked_at: AwareDatetime


# ---------------------------------------------------------------- access log (RD-009)
class AccessLogFilter(PageQuery):
    diagnosis_id: Id | None = None
    evidence_id: Id | None = None
    user_id: Id | None = None
    action: AccessAction | None = None
    outcome: AccessOutcome | None = None
    accessed_from: AwareDatetime | None = None
    accessed_before: AwareDatetime | None = None


class AccessLogRead(ApiModel):
    log_id: int
    user: UserBrief | None = None
    diagnosis_id: int | None = None
    evidence_id: int | None = None
    action: AccessAction
    outcome: AccessOutcome
    purpose_code: str | None = None
    accessed_at: AwareDatetime
    ip_address: IPv4Address | IPv6Address | None = None
