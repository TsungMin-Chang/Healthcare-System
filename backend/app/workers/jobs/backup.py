"""Back up the clinical database and the evidence store to a separate location. (DM-009)

`pg_dump --format=custom` of POSTGRES_URI (or BACKUP_POSTGRES_URI) plus a copy of EVIDENCE_DIR, in one
.tar file in BACKUP_DIR (its own Docker volume); each run appends one `backup_log` row with size and
SHA-256 checksum. pg_dump must be at least the server's version: the image installs PostgreSQL 17's
client tools for Supabase. Supabase also keeps its own daily backups; this one also holds the evidence
files and can be restored anywhere. Restore: `python scripts/restore_backup.py` (fresh database, load
the dump, copy the files back). See app/services/backup_service.py.
"""

from app.core.config import Settings
from app.core.database import create_db_engine
from app.services.backup_service import run_backup


def run(settings: Settings) -> None:
    engine = create_db_engine(settings)
    try:
        run_backup(engine, settings)
    finally:
        engine.dispose()
