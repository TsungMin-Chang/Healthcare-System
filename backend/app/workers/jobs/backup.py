"""Back up the clinical database and the evidence store to a separate location. (DM-009)

`pg_dump -Fc "$POSTGRES_URI"` plus a copy of EVIDENCE_DIR into BACKUP_DIR; record a `backup_log` row with
size and checksum. `pg_dump` must be at least the server's version (Supabase runs PostgreSQL 17; Debian's
default client is 15): add the PGDG apt repo to the image. Supabase also keeps its own daily backups.
Document and test the restore: fresh database, load the dump, copy files back.
"""

import logging

from app.core.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.warning("backup: not implemented yet (DM-009)")
