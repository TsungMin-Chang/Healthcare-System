"""Back up the clinical database and the evidence store to a separate location. (DM-009)

`pg_dump --format=custom` plus a copy of EVIDENCE_DIR, in one .tar file in BACKUP_DIR (its own
Docker volume); each run is recorded in `backup_log` with size and SHA-256 checksum.
Restore: `python scripts/restore_backup.py` (fresh database, load the dump, copy files back).
"""

import logging

from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory
from app.core.errors import Conflict
from app.schemas.enums import BackupStatus
from app.services.records_service import RecordsService

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            result = RecordsService(session, settings).run_backup()
    except Conflict:
        log.warning("backup: skipped, another backup is still running")
        return
    finally:
        engine.dispose()
    if result.status == BackupStatus.ok:
        log.info("backup %s ok: %s (%s bytes)", result.backup_id, result.target_uri, result.size_bytes)
    else:
        log.error("backup %s failed, see the error above", result.backup_id)