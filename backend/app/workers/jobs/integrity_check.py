"""Re-hash every stored evidence file and flag mismatches. (DM-010)

Update `evidence_file.integrity_status` and `last_verified_at`; missing files become `missing`.
One transaction per file, so a failure on one file does not undo the others.
"""

import logging

from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory
from app.repositories.postgres.evidence_storage_repository import EvidenceStorageRepository
from app.schemas.enums import IntegrityStatus
from app.services.records_service import RecordsService

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    counts = dict.fromkeys(IntegrityStatus, 0)
    try:
        with session_factory() as session:
            evidence_ids = EvidenceStorageRepository(session).list_active_ids()
            session.rollback()
            service = RecordsService(session, settings)
            for evidence_id in evidence_ids:
                try:
                    result = service.verify_integrity(evidence_id)
                except Exception:
                    session.rollback()
                    log.exception("integrity_check: evidence %s could not be checked", evidence_id)
                    continue
                counts[result.integrity_status] += 1
                if result.integrity_status != IntegrityStatus.ok:
                    log.warning("integrity_check: evidence %s is %s", evidence_id, result.integrity_status)
    finally:
        engine.dispose()
    log.info(
        "integrity_check: ok=%s mismatch=%s missing=%s",
        counts[IntegrityStatus.ok], counts[IntegrityStatus.mismatch], counts[IntegrityStatus.missing],
    )
