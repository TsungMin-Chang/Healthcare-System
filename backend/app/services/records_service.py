"""Records compliance (DM-001 ... DM-012): retention, destruction, signatures, privacy, backups, integrity."""

from datetime import UTC, datetime
import hashlib
import logging
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.storage import EvidenceMismatch, EvidenceMissing, EvidenceStore, EvidenceTooLarge
from app.repositories.postgres.backup_repository import BackupRepository
from app.repositories.postgres.consent_repository import ConsentRepository
from app.repositories.postgres.evidence_repository import EvidenceRepository
from app.repositories.postgres.privacy_repository import PrivacyRepository
from app.repositories.postgres.retention_repository import RetentionRepository
from app.repositories.postgres.signature_repository import SignatureRepository
from app.schemas.common import Page, PageQuery
from app.schemas.diagnosis import ConsentStatus, ConsentStatusQuery
from app.schemas.enums import BackupStatus, DestructionStatus, IntegrityStatus, Role
from app.schemas.records import (
    BackupRead,
    DestructionDecision,
    DestructionLogRead,
    DestructionRequestCreate,
    DestructionRequestFilter,
    DestructionRequestRead,
    ExpiringRecord,
    ExpiringRecordQuery,
    IntegrityCheckRead,
    NoticeAckCreate,
    NoticeAckRead,
    PrivacyNoticeCreate,
    PrivacyNoticeRead,
    ProcessingPurposeCreate,
    ProcessingPurposeRead,
    RetentionRuleCreate,
    RetentionRuleRead,
    SignatureCreate,
    SignatureRead,
    UnsignedDiagnosis,
    UnsignedDiagnosisQuery,
)

log = logging.getLogger(__name__)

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

    def list_expiring_records(self, query: ExpiringRecordQuery) -> list[ExpiringRecord]:
        """DM-002: diagnoses and evidence files whose retention ends within N days, read-only."""
        rows = RetentionRepository(self._session).expiring_within(query.within_days)
        records = [ExpiringRecord.model_validate(row) for row in rows]
        if query.record_type is not None:
            records = [record for record in records if record.record_type == query.record_type]
        return records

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

    def list_privacy_notices(self) -> list[PrivacyNoticeRead]:
        """DM-008: every published version, newest first. Read-only, so no commit."""
        rows = PrivacyRepository(self._session).list_notices()
        return [PrivacyNoticeRead.model_validate(row) for row in rows]

    def get_privacy_notice(self, notice_version: int) -> PrivacyNoticeRead:
        """DM-008: one version, or 404 if it was never published."""
        row = PrivacyRepository(self._session).get_notice(notice_version)
        if row is None:
            raise NotFound("Privacy notice", notice_version)
        return PrivacyNoticeRead.model_validate(row)

    def publish_privacy_notice(self, body: PrivacyNoticeCreate) -> PrivacyNoticeRead:
        """DM-008: the database assigns the next version; published versions are never edited."""
        repo = PrivacyRepository(self._session)
        try:
            row = repo.insert_notice(body.body)
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise Conflict(
                "privacy_notice_version_taken",
                "Another privacy notice was published at the same moment. Please try again.",
            )
        return PrivacyNoticeRead.model_validate(row)

    def acknowledge_privacy_notice(self, patient_id: int, body: NoticeAckCreate, principal: Principal) -> NoticeAckRead:
        """DM-008: store which notice version the patient saw, and when (database time)."""
        if principal.role == Role.patient and principal.patient_id != patient_id:
            raise ApiError(403, "forbidden", "Patients may only acknowledge notices for themselves.")
        if not ConsentRepository(self._session).patient_exists(patient_id):
            raise NotFound("Patient", patient_id)
        repo = PrivacyRepository(self._session)
        if repo.get_notice(body.notice_version) is None:
            raise NotFound("Privacy notice", body.notice_version)
        row = repo.insert_ack(patient_id, body.notice_version)
        if row is None:
            raise Conflict(
                "notice_already_acknowledged",
                f"Patient {patient_id} already acknowledged privacy notice version {body.notice_version}.",
            )
        self._session.commit()
        return NoticeAckRead.model_validate(row)

        # ------------------------------------------------------------ destruction (DM-003, DM-004)
    def list_destruction_requests(self, filters: DestructionRequestFilter) -> Page[DestructionRequestRead]:
        repo = RetentionRepository(self._session)
        status = filters.status.value if filters.status else None
        rows = repo.list_requests(status, filters.limit, filters.offset)
        return Page[DestructionRequestRead](
            items=[DestructionRequestRead(**row._mapping) for row in rows],
            total=repo.count_requests(status),
            limit=filters.limit,
            offset=filters.offset,
        )

    def get_destruction_request(self, request_id: int) -> DestructionRequestRead:
        row = RetentionRepository(self._session).get_request(request_id)
        if row is None:
            raise NotFound("destruction_request", request_id)
        return DestructionRequestRead(**row._mapping)

    def create_destruction_request(self, body: DestructionRequestCreate, principal: Principal) -> DestructionRequestRead:
        """DM-003: only records whose retention has ended can be requested."""
        repo = RetentionRepository(self._session)
        record_type = body.record_type.value
        record = repo.get_record_for_destruction(record_type, body.record_id)
        if record is None:
            raise NotFound(record_type, body.record_id)
        if record.under_retention:
            raise Conflict(
                "under_retention",
                f"{record_type} {body.record_id} (or one of its evidence files) is still under retention.",
            )
        if repo.has_open_request(record_type, body.record_id):
            raise Conflict("destruction_request_exists", f"{record_type} {body.record_id} already has an open request.")
        request_id = repo.insert_request(record_type, body.record_id, principal.user_id)
        self._session.commit()
        return self.get_destruction_request(request_id)

    def decide_destruction(self, request_id: int, body: DestructionDecision, principal: Principal) -> DestructionRequestRead:
        """DM-003 / DM-004: on approval delete the stored file, then the rows, and write destruction_log."""
        repo = RetentionRepository(self._session)
        request = repo.get_request(request_id, for_update=True)
        if request is None:
            raise NotFound("destruction_request", request_id)
        if request.status != DestructionStatus.pending:
            raise Conflict("already_decided", f"Destruction request {request_id} is already {request.status}.")

        if body.status == DestructionStatus.rejected:
            repo.set_request_status(request_id, DestructionStatus.rejected.value, principal.user_id)
            self._session.commit()
            return self.get_destruction_request(request_id)

        # Check again: the record may have changed since the request was made.
        record = repo.get_record_for_destruction(request.record_type, request.record_id)
        if record is None:
            raise NotFound(request.record_type, request.record_id)
        if record.under_retention:
            raise Conflict("under_retention", f"{request.record_type} {request.record_id} is still under retention.")

        repo.set_request_status(request_id, DestructionStatus.approved.value, principal.user_id)
        self._destroy(repo, request.record_type, record, principal.user_id)
        repo.set_request_status(request_id, DestructionStatus.done.value, principal.user_id)
        self._session.commit()  # rows deleted + destruction_log written in one transaction
        return self.get_destruction_request(request_id)

    def _destroy(self, repo: RetentionRepository, record_type: str, record, approved_by: int) -> None:
        """DM-004: delete the stored file(s) first, then the rows; log only IDs and hashes."""
        store = EvidenceStore(self._settings.evidence_dir)
        if record_type == "evidence":
            store.delete(record.storage_uri)
            repo.delete_evidence(record.record_id)
            repo.insert_log("evidence", record.record_id, record.file_sha256, approved_by, "file_and_row_deleted")
            return
        # A diagnosis takes its evidence files with it (evidence_file.diagnosis_id is a FK).
        for evidence in repo.list_diagnosis_evidence(record.record_id):
            store.delete(evidence.storage_uri)
            repo.delete_evidence(evidence.evidence_id)
            repo.insert_log("evidence", evidence.evidence_id, evidence.sha256, approved_by, "file_and_row_deleted")
        repo.delete_diagnosis(record.record_id)
        repo.insert_log("diagnosis", record.record_id, record.file_sha256, approved_by, "row_deleted")

    def list_destruction_logs(self, page: PageQuery) -> Page[DestructionLogRead]:
        repo = RetentionRepository(self._session)
        rows = repo.list_logs(page.limit, page.offset)
        return Page[DestructionLogRead](
            items=[DestructionLogRead(**row._mapping) for row in rows],
            total=repo.count_logs(),
            limit=page.limit,
            offset=page.offset,
        )

    # ------------------------------------------------------------ evidence security (DM-010, DM-011)
    def _evidence_store(self) -> EvidenceStore:
        return EvidenceStore(self._settings.evidence_dir, self._settings.jwt_secret.get_secret_value())

    def _check_file(self, row) -> tuple[IntegrityStatus, str | None, bytes | None]:
        """Decrypt and re-hash one stored file: (status, actual_sha256, plaintext)."""
        try:
            data = self._evidence_store().read_verified(row.storage_uri, row.encryption_key_id, row.sha256)
        except EvidenceMissing:
            return IntegrityStatus.missing, None, None
        except EvidenceMismatch as exc:
            return IntegrityStatus.mismatch, exc.actual_sha256, None
        return IntegrityStatus.ok, row.sha256, data

    def verify_integrity(self, evidence_id: int) -> IntegrityCheckRead:
        """DM-010: re-hash the stored file; update integrity_status / last_verified_at."""
        repo = EvidenceRepository(self._session)
        row = repo.get_stored(evidence_id)
        if row is None:
            raise NotFound("evidence_file", evidence_id)
        status, actual_sha256, _ = self._check_file(row)
        verified_at = repo.set_integrity(evidence_id, status.value)
        self._session.commit()
        return IntegrityCheckRead(
            evidence_id=evidence_id,
            expected_sha256=row.sha256,
            actual_sha256=actual_sha256,
            integrity_status=status,
            verified_at=verified_at,
        )

    def store_evidence(
        self, file: BinaryIO, file_type: str, mime_type: str | None, captured_at: datetime, uploaded_by: int,
        diagnosis_id: int | None = None, appointment_id: int | None = None,
    ) -> int:
        """For the RD upload routes: hash (DM-010), encrypt and store (DM-011), save metadata. Returns evidence_id."""
        store = self._evidence_store()
        try:
            stored = store.put(file, self._settings.evidence_max_bytes)
        except EvidenceTooLarge as exc:
            raise ApiError(413, "file_too_large", str(exc)) from None
        try:
            evidence_id = EvidenceRepository(self._session).insert(
                diagnosis_id, appointment_id, uploaded_by, file_type, stored.storage_uri, stored.sha256,
                stored.size_bytes, mime_type, captured_at, stored.encryption_key_id,
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            store.delete(stored.storage_uri)  # no row, so no orphan file
            raise
        return evidence_id

    def read_evidence(self, evidence_id: int) -> tuple[bytes, str | None]:
        """For the RD download route: decrypt and verify before serving (DM-010, DM-011). Returns (bytes, mime_type)."""
        repo = EvidenceRepository(self._session)
        row = repo.get_stored(evidence_id)
        if row is None:
            raise NotFound("evidence_file", evidence_id)
        status, _, data = self._check_file(row)
        repo.set_integrity(evidence_id, status.value)
        self._session.commit()
        if status == IntegrityStatus.missing:
            raise Conflict("integrity_missing", f"Evidence file {evidence_id} is missing from the store.")
        if status == IntegrityStatus.mismatch:
            raise Conflict("integrity_mismatch", f"Evidence file {evidence_id} does not match its SHA-256 hash.")
        return data, row.mime_type
   
    # ---------------------------------------------------------------- signatures (DM-005)
    def sign_diagnosis(self, diagnosis_id: int, body: SignatureCreate, principal: Principal) -> SignatureRead:
        repo = SignatureRepository(self._session)
        row = repo.get_signature_state(diagnosis_id)
        if row is None:
            raise NotFound("Diagnosis", diagnosis_id)

        if principal.role == Role.doctor:
            if body.signature_type != "doctor":
                raise ApiError(403, "forbidden", "Doctors can only apply a doctor signature.")
            if principal.doctor_id != row.doctor_id:
                raise ApiError(403, "forbidden", "Only the diagnosing doctor can sign this record.")
        elif body.signature_type != "institutional":
            raise ApiError(403, "forbidden", "Administrators can only apply an institutional signature.")

        if row.signature_type == "doctor":
            raise Conflict("already_signed", f"Diagnosis {diagnosis_id} is already signed by the doctor.")
        if row.signature_type == "institutional" and body.signature_type == "institutional":
            raise Conflict("already_signed", f"Diagnosis {diagnosis_id} already has an institutional signature.")

        signed = repo.sign(diagnosis_id, body.signature_type, body.signature)
        self._session.commit()
        return SignatureRead.model_validate(signed._mapping)

    def list_unsigned_diagnoses(self, query: UnsignedDiagnosisQuery, principal: Principal) -> list[UnsignedDiagnosis]:
        doctor_id = query.doctor_id
        if principal.role == Role.doctor:
            doctor_id = principal.doctor_id  # a doctor only sees their own records
        rows = SignatureRepository(self._session).list_unsigned(doctor_id, query.overdue_only)
        return [UnsignedDiagnosis.model_validate(r._mapping) for r in rows]

    # ------------------------------------------------------------ backups (DM-009)
    def list_backups(self, page: PageQuery) -> Page[BackupRead]:
        repo = BackupRepository(self._session)
        rows = repo.list_page(page.limit, page.offset)
        return Page[BackupRead](
            items=[BackupRead.model_validate(row._mapping) for row in rows],
            total=repo.count(),
            limit=page.limit,
            offset=page.offset,
        )

    def run_backup(self) -> BackupRead:
        """DM-009: pg_dump + copy of the evidence store, in one .tar file in BACKUP_DIR, logged in backup_log."""
        repo = BackupRepository(self._session)
        if repo.running_exists():
            raise Conflict("backup_running", "Another backup is still running.")
        stamp = datetime.now(self._settings.tz).strftime("%Y%m%d_%H%M%S")
        target = self._settings.backup_dir / f"backup_{stamp}.tar"
        row = repo.start(target.as_uri())
        self._session.commit()  # other callers now see 'running'

        try:
            size_bytes, checksum = self._write_backup(target)
        except Exception:
            log.exception("backup %s failed", row.backup_id)
            target.unlink(missing_ok=True)
            row = repo.finish(row.backup_id, BackupStatus.failed.value, None, None)
        else:
            row = repo.finish(row.backup_id, BackupStatus.ok.value, size_bytes, checksum)
        self._session.commit()
        return BackupRead.model_validate(row._mapping)

    def _write_backup(self, target: Path) -> tuple[int, str]:
        """Write database.dump (pg_dump custom format) and evidence/ into target. Returns (size, sha256)."""
        s = self._settings
        target.parent.mkdir(parents=True, exist_ok=True)
        env = {
            **os.environ,
            "PGPASSWORD": s.postgres_password.get_secret_value(),
            "PGSSLMODE": s.postgres_sslmode,
        }
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            dump = Path(tmp) / "database.dump"
            result = subprocess.run(
                [
                    "pg_dump", "--format=custom",
                    "--host", s.postgres_host, "--port", str(s.postgres_port),
                    "--username", s.postgres_user, "--dbname", s.postgres_db,
                    "--file", str(dump),
                ],
                env=env, capture_output=True, text=True, timeout=3600,
            )
            if result.returncode != 0:
                raise RuntimeError(f"pg_dump failed: {result.stderr.strip()}")
            with tarfile.open(target, "w") as tar:
                tar.add(dump, arcname="database.dump")
                if s.evidence_dir.is_dir():
                    tar.add(s.evidence_dir, arcname="evidence")

        sha256 = hashlib.sha256()
        with target.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                sha256.update(chunk)
        return target.stat().st_size, sha256.hexdigest()