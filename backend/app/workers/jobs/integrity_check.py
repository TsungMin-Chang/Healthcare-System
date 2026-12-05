"""Re-hash every stored evidence file and flag mismatches. (DM-010)

Update `evidence_file.integrity_status` and `last_verified_at`; missing files become `missing`.
"""

import logging

from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory
from app.repositories.postgres.evidence_repository import EvidenceRepository
from app.schemas.enums import IntegrityStatus
from app.services.records_service import RecordsService

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    counts = {status: 0 for status in IntegrityStatus}
    try:
        with session_factory() as session:
            service = RecordsService(session, settings)
            for evidence_id in EvidenceRepository(session).list_active_ids():
                result = service.verify_integrity(evidence_id)
                counts[result.integrity_status] += 1
                if result.integrity_status != IntegrityStatus.ok:
                    log.warning("integrity_check: evidence %s is %s", evidence_id, result.integrity_status)
    finally:
        engine.dispose()
    log.info(
        "integrity_check: ok=%s mismatch=%s missing=%s",
        counts[IntegrityStatus.ok], counts[IntegrityStatus.mismatch], counts[IntegrityStatus.missing],
    )