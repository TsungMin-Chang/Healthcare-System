"""Break a stored evidence file on purpose, to show the integrity check (DM-010) finding it.

    docker compose exec backend python scripts/dev_evidence.py --tamper   # change one byte of the newest file
    docker compose exec backend python scripts/dev_evidence.py --remove   # delete the newest file from disk

Upload a file first (POST /api/diagnoses/{id}/evidence-files); afterwards
POST /api/evidence-files/{id}/integrity-checks reports `mismatch` or `missing`. Run it inside the
backend container. Refuses to run when APP_ENV=production.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine  # noqa: E402
from app.repositories.postgres.evidence_storage_repository import (
    EvidenceStorageRepository,  # noqa: E402
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--tamper", action="store_true", help="flip one byte of the newest stored file")
    action.add_argument("--remove", action="store_true", help="delete the newest stored file from disk")
    args = parser.parse_args()

    settings = get_settings()
    if settings.app_env == "production":
        sys.exit("dev_evidence.py is disabled when APP_ENV=production")
    engine = create_db_engine(settings)
    try:
        with Session(engine) as session:
            repo = EvidenceStorageRepository(session)
            ids = repo.list_active_ids()
            row = repo.get_active(ids[-1]) if ids else None
    finally:
        engine.dispose()
    if row is None:
        sys.exit("No evidence file yet: upload one first.")

    path = settings.evidence_dir / row.storage_uri
    if args.remove:
        path.unlink(missing_ok=True)
        print(f"evidence_id={row.evidence_id}: file removed from disk")
    else:
        blob = bytearray(path.read_bytes())
        blob[-1] ^= 0x01
        path.write_bytes(bytes(blob))
        print(f"evidence_id={row.evidence_id}: one byte changed on disk")


if __name__ == "__main__":
    main()
