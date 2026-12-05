"""Records compliance (DM-001 ... DM-012): retention, destruction, signatures, privacy, backups, integrity."""

from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.repositories.postgres.consent_repository import ConsentRepository
from app.repositories.postgres.retention_repository import RetentionRepository
from app.schemas.diagnosis import ConsentStatus, ConsentStatusQuery
from app.schemas.enums import Role
from app.schemas.records import (
    DestructionDecision,
    DestructionRequestRead,
    IntegrityCheckRead,
    ProcessingPurposeCreate,
    ProcessingPurposeRead,
    RetentionRuleCreate,
    RetentionRuleRead,
)


class RecordsService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def list_retention_rules(self) -> list[RetentionRuleRead]:
        """DM-012: every rule, read-only, so no commit."""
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
                f"A {body.record_kind.value} rule effective from {body.effective_from} already exists.",
            )
        return RetentionRuleRead.model_validate(row)

    def list_processing_purposes(self) -> list[ProcessingPurposeRead]:
        """DM-006: every purpose with its lawful basis, read-only, so no commit."""
        rows = ConsentRepository(self._session).list_purposes()
        return [ProcessingPurposeRead.model_validate(row) for row in rows]

    def create_processing_purpose(self, body: ProcessingPurposeCreate) -> ProcessingPurposeRead:
        """DM-006: purpose_code is the primary key, so a repeated code is a 409."""
        repo = ConsentRepository(self._session)
        try:
            row = repo.insert_purpose(
                purpose_code=body.purpose_code,
                description=body.description,
                lawful_basis=body.lawful_basis,
            )
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise Conflict(
                "processing_purpose_exists",
                f"A processing purpose with code '{body.purpose_code}' already exists.",
            )
        return ProcessingPurposeRead.model_validate(row)

    def consent_status(self, patient_id: int, query: ConsentStatusQuery, principal: Principal) -> ConsentStatus:
        """DM-007: does an active consent cover this scope? Read-only, so no commit."""
        if principal.role == Role.patient and principal.patient_id != patient_id:
            raise ApiError(403, "forbidden", "Patients may only check their own consents.")
        repo = ConsentRepository(self._session)
        if not repo.patient_exists(patient_id):
            raise NotFound("Patient", patient_id)
        row = repo.active_consent(patient_id, query.consent_type.value, query.appointment_id)
        return ConsentStatus(
            patient_id = patient_id,
            consent_type = query.consent_type,
            appointment_id = query.appointment_id,
            active = row is not None,
            consent_id = row.consent_id if row is not None else None,
            checked_at = datetime.now(UTC),
        )

    def decide_destruction(self, request_id: int, body: DestructionDecision, principal: Principal) -> DestructionRequestRead:
        """DM-003 / DM-004: on approval delete the stored file, then the rows, and write destruction_log."""
        raise NotImplementedError

    def verify_integrity(self, evidence_id: int, principal: Principal) -> IntegrityCheckRead:
        """DM-010: re-hash the stored file; update integrity_status / last_verified_at."""
        raise NotImplementedError