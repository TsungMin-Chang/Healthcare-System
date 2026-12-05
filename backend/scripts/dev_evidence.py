"""Create and break test evidence files, to try DM-010 / DM-011 before the upload routes exist.

    docker compose exec backend python scripts/dev_evidence.py           # store a new encrypted file for diagnosis 4
    docker compose exec backend python scripts/dev_evidence.py --tamper  # change one byte of the newest file
    docker compose exec backend python scripts/dev_evidence.py --remove  # delete the newest file from disk

Run it inside the backend container. Refuses to run when APP_ENV=production.
"""

import argparse
import io
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine, create_session_factory  # noqa: E402
from app.services.records_service import RecordsService  # noqa: E402

PLAINTEXT = b"TEST EVIDENCE IMAGE - synthetic data only. " * 50


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--diagnosis-id", type=int, default=4)
    parser.add_argument("--tamper", action="store_true", help="flip one byte of the newest stored file")
    parser.add_argument("--remove", action="store_true", help="delete the newest stored file from disk")
    args = parser.parse_args()

    settings = get_settings()
    if settings.app_env == "production":
        sys.exit("dev_evidence.py is disabled when APP_ENV=production")
    engine = create_db_engine(settings)
    with create_session_factory(engine)() as session:
        if args.tamper or args.remove:
            row = session.execute(text(
                "SELECT evidence_id, storage_uri FROM evidence_file "
                "WHERE deleted_at IS NULL ORDER BY evidence_id DESC LIMIT 1"
            )).first()
            if row is None:
                sys.exit("No evidence file yet: run this script without options first.")
            path = settings.evidence_dir / row.storage_uri
            if args.remove:
                path.unlink(missing_ok=True)
                print(f"evidence_id={row.evidence_id}: file removed from disk")
            else:
                blob = bytearray(path.read_bytes())
                blob[-1] ^= 0x01
                path.write_bytes(bytes(blob))
                print(f"evidence_id={row.evidence_id}: one byte changed on disk")
            return

        uploaded_by = session.execute(text("SELECT MIN(user_id) FROM app_user")).scalar_one()
        if uploaded_by is None:
            sys.exit("app_user is empty: insert a user first.")
        evidence_id = RecordsService(session, settings).store_evidence(
            io.BytesIO(PLAINTEXT), "image", "image/png", datetime.now(timezone.utc), uploaded_by,
            diagnosis_id=args.diagnosis_id,
        )
        row = session.execute(text(
            "SELECT storage_uri, sha256, encryption_key_id FROM evidence_file WHERE evidence_id = :id"
        ), {"id": evidence_id}).one()
        on_disk = (settings.evidence_dir / row.storage_uri).read_bytes()
        print(f"evidence_id={evidence_id}")
        print(f"sha256={row.sha256}")
        print(f"key_id={row.encryption_key_id}  file={settings.evidence_dir / row.storage_uri}")
        print(f"plaintext readable on disk: {b'TEST EVIDENCE' in on_disk}")
    engine.dispose()


if __name__ == "__main__":
    main()