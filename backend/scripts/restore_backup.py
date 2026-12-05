"""Restore a backup made by DM-009 into a fresh database and copy the evidence files back.

    docker compose exec backend python scripts/restore_backup.py                  # newest 'ok' backup
    docker compose exec backend python scripts/restore_backup.py --backup-id 3    # a specific one

Steps: check the file's SHA-256 against backup_log, create the database --target-db
(default healthcare_restore; dropped first if it exists), load the dump with pg_restore,
then copy into EVIDENCE_DIR every evidence file that is missing there (existing files are
never overwritten). Run it inside the backend container. The live database is never touched:
to switch over, point POSTGRES_DB at the restored database.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine, create_session_factory  # noqa: E402
from app.repositories.postgres.backup_repository import BackupRepository  # noqa: E402


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backup-id", type=int, help="backup_log.backup_id (default: newest 'ok' backup)")
    parser.add_argument("--target-db", default="healthcare_restore", help="database to create and load")
    args = parser.parse_args()

    settings = get_settings()
    if args.target_db == settings.postgres_db:
        sys.exit(f"Refusing to overwrite the live database '{settings.postgres_db}': choose another --target-db.")

    # 1. find the backup and check that the file is intact
    engine = create_db_engine(settings)
    with create_session_factory(engine)() as session:
        repo = BackupRepository(session)
        row = repo.get(args.backup_id) if args.backup_id else repo.latest_ok()
    engine.dispose()
    if row is None or row.status != "ok":
        sys.exit("No finished ('ok') backup found with that id.")
    archive = Path(unquote(urlparse(row.target_uri).path))
    if not archive.is_file():
        sys.exit(f"Backup file not found: {archive}")
    if sha256_of(archive) != row.checksum:
        sys.exit(f"Checksum mismatch: {archive} was changed after backup {row.backup_id}.")
    print(f"backup {row.backup_id}: {archive} (checksum ok)")

    env = {
        **os.environ,
        "PGPASSWORD": settings.postgres_password.get_secret_value(),
        "PGSSLMODE": settings.postgres_sslmode,
    }
    conn = ["--host", settings.postgres_host, "--port", str(settings.postgres_port), "--username", settings.postgres_user]

    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")

        # 2. fresh database + load the dump
        subprocess.run(["dropdb", *conn, "--if-exists", args.target_db], env=env, check=True)
        subprocess.run(["createdb", *conn, "--template=template0", args.target_db], env=env, check=True)
        result = subprocess.run(
            ["pg_restore", *conn, "--no-owner", "--dbname", args.target_db, str(Path(tmp) / "database.dump")],
            env=env,
        )
        if result.returncode != 0:
            print("warning: pg_restore reported errors (see above); checking the data anyway")
        print(f"database '{args.target_db}' restored")

        # 3. copy back the evidence files that are missing
        restored = skipped = 0
        source = Path(tmp) / "evidence"
        if source.is_dir():
            for file in source.rglob("*"):
                if not file.is_file():
                    continue
                destination = settings.evidence_dir / file.relative_to(source)
                if destination.exists():
                    skipped += 1
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file, destination)
                restored += 1
        print(f"evidence files copied back: {restored} (already present: {skipped})")

    # 4. quick check of the restored database
    url = settings.postgres_url.set(database=args.target_db)
    check = create_engine(url)
    with check.connect() as connection:
        for table in ("diagnosis", "evidence_file", "backup_log"):
            count = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            print(f"  {table}: {count} rows")
    check.dispose()


if __name__ == "__main__":
    main()