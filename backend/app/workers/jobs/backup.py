"""Back up the clinical database and the evidence store to a separate location. (DM-009)

`pg_dump -Fc` plus a copy of EVIDENCE_DIR into BACKUP_DIR; record a `backup_log` row with size and checksum.
The image needs a PostgreSQL 16 `pg_dump` (Debian's default client is 15): add the PGDG apt repo or
run this job in a container based on the database image.
Document and test the restore: fresh database, load the dump, copy files back.
"""

import logging

from app.core.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.warning("backup: not implemented yet (DM-009)")
