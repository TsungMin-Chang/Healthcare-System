"""Remote diagnosis (RD-001 ... RD-009) with consent checks (DM-007) and access logging.

Every clinical read or write appends to `access_log` (RD-009), including denied attempts,
so access checks here must log before raising 403/404.
"""

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.schemas.diagnosis import DiagnosisCreate, DiagnosisRead, DiagnosisTimeline, EvidenceFileRead
from app.schemas.enums import EvidenceFileType


class DiagnosisService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def timeline(self, patient_id: int, principal: Principal) -> DiagnosisTimeline:
        """RD-001 / RD-007: logged read function; doctors need an appointment with the patient."""
        raise NotImplementedError

    def create(self, body: DiagnosisCreate, principal: Principal) -> DiagnosisRead:
        """RD-002 / RD-004: doctor from the token, identity method required, diagnosis consent (DM-007)."""
        raise NotImplementedError

    def upload_evidence(
        self, principal: Principal, file: UploadFile, file_type: EvidenceFileType,
        diagnosis_id: int | None = None, appointment_id: int | None = None,
    ) -> EvidenceFileRead:
        """RD-003 / RD-008: check type/size, recording consent, SHA-256 (DM-010), encrypt (DM-011), log."""
        raise NotImplementedError
