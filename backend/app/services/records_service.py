"""Records compliance (DM-001 ... DM-012): retention, destruction, signatures, privacy, backups, integrity."""

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.errors import Conflict
from app.core.config import Settings
from app.core.security import Principal
from app.repositories.postgres.retention_repository import RetentionRepository
from app.schemas.records import (
    DestructionDecision,
    IntegrityCheckRead,
    RetentionRuleCreate,
    RetentionRuleRead,
    DestructionRequestRead,
)


class RecordsService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def list_retention_rules(self) -> list[RetentionRuleRead]:
        rows = RetentionRepository(self._session).list_rules()
        return [RetentionRuleRead.model_validate(row) for row in rows]

    def create_retention_rule(self, body: RetentionRuleCreate) -> RetentionRuleRead:
        """DM-012: rules are versioned by effective_from, never edited."""
        repo = RetentionRepository(self._session)
        try:
            row = repo.insert_rule(
                record_kind=body.record_kind.value,
                min_years=body.min_years,
                years_after_majority=body.years_after_majority,
                basis=body.basis,
                effective_from=body.effective_from,
            )
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise Conflict(
                "retention_rule_exists",
                f"A {body.record_kind.value} rule effective from {body.effective_from} already exists."
            )
        return RetentionRuleRead.model_validate(row)

    def decide_destruction(self, request_id: int, body: DestructionDecision, principal: Principal) -> DestructionRequestRead:
        """DM-003 / DM-004: on approval delete the stored file, then the rows, and write destruction_log."""
        raise NotImplementedError

    def verify_integrity(self, evidence_id: int, principal: Principal) -> IntegrityCheckRead:
        """DM-010: re-hash the stored file; update integrity_status / last_verified_at."""
        raise NotImplementedError
