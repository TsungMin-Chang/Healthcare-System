"""Records compliance (DM-001 ... DM-012): retention, destruction, signatures, privacy, backups, integrity."""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.schemas.records import DestructionDecision, DestructionRequestRead, IntegrityCheckRead


class RecordsService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def decide_destruction(self, request_id: int, body: DestructionDecision, principal: Principal) -> DestructionRequestRead:
        """DM-003 / DM-004: on approval delete the stored file, then the rows, and write destruction_log."""
        raise NotImplementedError

    def verify_integrity(self, evidence_id: int, principal: Principal) -> IntegrityCheckRead:
        """DM-010: re-hash the stored file; update integrity_status / last_verified_at."""
        raise NotImplementedError
